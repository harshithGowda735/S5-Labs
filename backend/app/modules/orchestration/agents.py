"""Bounded specialized S5 analytical agents reusing deterministic backend services."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.document import Document
from app.database.models.obligation import ContractObligation
from app.database.models.spend import SpendRecord
from app.database.models.usage import UsageSnapshot
from app.database.models.vendor import Vendor
from app.modules.audit.service import sanitize_audit_payload
from app.modules.orchestration.schemas import (
    AgentResult,
    EvidenceRef,
    ProposedAction,
)
from app.modules.reconciliation.service import ReconciliationService

_PII_KEYS = frozenset({"email", "full_name", "phone", "ssn", "tax_id"})


def sanitize_workflow_payload(value: Any) -> Any:
    """Strip credentials, private keys, raw tokens, and unnecessary PII from workflow state."""
    cleaned = sanitize_audit_payload(value)
    if isinstance(cleaned, dict):
        return {
            k: ("[REDACTED_PII]" if str(k).lower() in _PII_KEYS else sanitize_workflow_payload(v))
            for k, v in cleaned.items()
        }
    if isinstance(cleaned, list):
        return [sanitize_workflow_payload(item) for item in cleaned]
    return cleaned


def _load_validated_vendor_obligations(
    session: Session,
    tenant_id: UUID,
    vendor_id: UUID | None,
    obligation_types: tuple[str, ...] | None = None,
) -> tuple[list[ContractObligation], int]:
    """Load validated active obligations and count of unvalidated obligations."""
    doc_ids_stmt = select(Document.id).where(Document.tenant_id == tenant_id)
    if vendor_id is not None:
        doc_ids_stmt = doc_ids_stmt.where(Document.vendor_id == vendor_id)
    doc_ids = list(session.execute(doc_ids_stmt).scalars().all())
    if not doc_ids:
        return [], 0

    stmt = select(ContractObligation).where(
        ContractObligation.tenant_id == tenant_id,
        ContractObligation.document_id.in_(doc_ids),
        ContractObligation.is_active.is_(True),
    )
    if obligation_types is not None:
        stmt = stmt.where(ContractObligation.obligation_type.in_(obligation_types))
    all_obs = list(session.execute(stmt).scalars().all())
    validated = [o for o in all_obs if o.validation_status == "VALIDATED"]
    unvalidated_count = sum(1 for o in all_obs if o.validation_status != "VALIDATED")
    return validated, unvalidated_count


def _obligation_to_evidence(ob: ContractObligation) -> EvidenceRef:
    return EvidenceRef(
        source_type="CONTRACT_OBLIGATION",
        record_id=str(ob.id),
        document_id=str(ob.document_id),
        page_number=ob.page_number,
        excerpt=ob.evidence_text[:240],
    )


class ContractAnalysisAgent:
    """Bounded agent: analyzes validated contractual obligations and evidence."""

    agent_id = "contract_agent"

    def run(
        self,
        *,
        session: Session,
        context: AuthenticatedContext,
        vendor_id: UUID | None,
        params: dict[str, Any],
    ) -> AgentResult:
        _ = params
        now = datetime.now(UTC)
        validated, unvalidated_count = _load_validated_vendor_obligations(
            session, context.tenant_id, vendor_id
        )
        warnings: list[str] = []
        if unvalidated_count > 0:
            warnings.append(
                f"{unvalidated_count} unvalidated/pending obligation(s) excluded from analysis."
            )
        if not validated:
            return AgentResult(
                task_id=uuid4(),
                tenant_id=context.tenant_id,
                agent_id=self.agent_id,
                status="INSUFFICIENT_EVIDENCE",
                structured_result={"validated_obligations": [], "count": 0},
                evidence_references=[],
                confidence=0.2,
                warnings=warnings or ["No validated active contractual obligations found."],
                proposed_actions=[],
                created_at=now,
            )

        evidence = [_obligation_to_evidence(ob) for ob in validated]
        summary_items = [
            {
                "id": str(ob.id),
                "obligation_type": ob.obligation_type,
                "normalized_value": ob.normalized_value,
                "page_number": ob.page_number,
            }
            for ob in validated
        ]
        return AgentResult(
            task_id=uuid4(),
            tenant_id=context.tenant_id,
            agent_id=self.agent_id,
            status="SUCCEEDED",
            structured_result={"validated_obligations": summary_items, "count": len(validated)},
            evidence_references=evidence,
            confidence=0.95,
            warnings=warnings,
            proposed_actions=[],
            created_at=now,
        )


class SpendAnalysisAgent:
    """Bounded agent: analyzes spend records & contract reconciliation variances."""

    agent_id = "spend_agent"

    def run(
        self,
        *,
        session: Session,
        context: AuthenticatedContext,
        vendor_id: UUID | None,
        params: dict[str, Any],
    ) -> AgentResult:
        now = datetime.now(UTC)
        if vendor_id is None:
            return AgentResult(
                task_id=uuid4(),
                tenant_id=context.tenant_id,
                agent_id=self.agent_id,
                status="INSUFFICIENT_EVIDENCE",
                structured_result={},
                evidence_references=[],
                confidence=0.0,
                warnings=["vendor_id is required for spend analysis."],
                proposed_actions=[],
                created_at=now,
            )

        vendor = session.execute(
            select(Vendor).where(Vendor.id == vendor_id, Vendor.tenant_id == context.tenant_id)
        ).scalar_one_or_none()
        if vendor is None:
            return AgentResult(
                task_id=uuid4(),
                tenant_id=context.tenant_id,
                agent_id=self.agent_id,
                status="FAILED",
                structured_result={},
                evidence_references=[],
                confidence=0.0,
                warnings=[f"Vendor '{vendor_id}' not found in tenant."],
                proposed_actions=[],
                created_at=now,
            )

        spends = list(
            session.execute(
                select(SpendRecord).where(
                    SpendRecord.tenant_id == context.tenant_id,
                    SpendRecord.vendor_id == vendor_id,
                )
            )
            .scalars()
            .all()
        )
        if not spends:
            return AgentResult(
                task_id=uuid4(),
                tenant_id=context.tenant_id,
                agent_id=self.agent_id,
                status="INSUFFICIENT_EVIDENCE",
                structured_result={"vendor_id": str(vendor_id), "invoice_count": 0},
                evidence_references=[],
                confidence=0.25,
                warnings=["No spend records found for vendor."],
                proposed_actions=[],
                created_at=now,
            )

        reconciler = ReconciliationService(session=session, context=context)
        recon = reconciler.reconcile_vendor(vendor_id)
        evidence = [
            EvidenceRef(
                source_type="SPEND_RECORD",
                record_id=str(sp.id),
                excerpt=(
                    f"Invoice {sp.invoice_number}: {sp.amount_minor} minor "
                    f"{sp.currency} ({sp.payment_status})"
                ),
            )
            for sp in spends[:20]
        ]

        has_discrepancy = any(
            f.severity in {"WARNING", "HIGH"} and f.category == "SPEND" for f in recon.findings
        )
        warnings = [f.message for f in recon.findings]
        proposed: list[ProposedAction] = []
        if params.get("propose_payment_amount") is not None:
            proposed.append(
                ProposedAction(
                    action_type="INVOICE_PAYMENT",
                    actor_id=self.agent_id,
                    vendor_id=vendor_id,
                    resource_type="invoice",
                    resource_id=str(spends[0].invoice_number),
                    proposed_parameters={"amount": float(params["propose_payment_amount"])},
                    context_data={"vendor_name": vendor.name, "currency": spends[0].currency},
                    rationale="Proposed invoice payment evaluation against contract spend policy.",
                )
            )

        total_spend_minor = sum(s.total_spend_minor for s in recon.spend_by_currency)
        return AgentResult(
            task_id=uuid4(),
            tenant_id=context.tenant_id,
            agent_id=self.agent_id,
            status="NEEDS_REVIEW" if has_discrepancy else "SUCCEEDED",
            structured_result={
                "vendor_id": str(vendor_id),
                "invoice_count": len(spends),
                "total_spend_minor": total_spend_minor,
                "currency_count": len(recon.spend_by_currency),
                "finding_count": len(recon.findings),
            },
            evidence_references=evidence,
            confidence=0.9 if not has_discrepancy else 0.75,
            warnings=warnings,
            proposed_actions=proposed,
            created_at=now,
        )


class UsageAnalysisAgent:
    """Bounded agent: analyzes license utilization and proposes seat rightsizing."""

    agent_id = "usage_agent"

    def run(
        self,
        *,
        session: Session,
        context: AuthenticatedContext,
        vendor_id: UUID | None,
        params: dict[str, Any],
    ) -> AgentResult:
        now = datetime.now(UTC)
        if vendor_id is None:
            return AgentResult(
                task_id=uuid4(),
                tenant_id=context.tenant_id,
                agent_id=self.agent_id,
                status="INSUFFICIENT_EVIDENCE",
                structured_result={},
                evidence_references=[],
                confidence=0.0,
                warnings=["vendor_id is required for usage analysis."],
                proposed_actions=[],
                created_at=now,
            )

        snapshots = list(
            session.execute(
                select(UsageSnapshot)
                .where(
                    UsageSnapshot.tenant_id == context.tenant_id,
                    UsageSnapshot.vendor_id == vendor_id,
                )
                .order_by(UsageSnapshot.snapshot_date.desc())
                .limit(10)
            )
            .scalars()
            .all()
        )
        if not snapshots:
            return AgentResult(
                task_id=uuid4(),
                tenant_id=context.tenant_id,
                agent_id=self.agent_id,
                status="INSUFFICIENT_EVIDENCE",
                structured_result={"vendor_id": str(vendor_id), "snapshot_count": 0},
                evidence_references=[],
                confidence=0.2,
                warnings=["No usage snapshots found for vendor."],
                proposed_actions=[],
                created_at=now,
            )

        reconciler = ReconciliationService(session=session, context=context)
        recon = reconciler.reconcile_vendor(vendor_id)
        latest = snapshots[0]
        evidence = [
            EvidenceRef(
                source_type="USAGE_SNAPSHOT",
                record_id=str(latest.id),
                excerpt=(
                    f"Date {latest.snapshot_date}: purchased={latest.purchased_seats}, "
                    f"active_users={latest.active_users}"
                ),
            )
        ]

        lic = recon.license_reconciliations[0] if recon.license_reconciliations else None
        proposed: list[ProposedAction] = []
        target_seats_override = params.get("target_seats")
        if target_seats_override is not None:
            proposed.append(
                ProposedAction(
                    action_type="SEAT_MODIFICATION",
                    actor_id=self.agent_id,
                    vendor_id=vendor_id,
                    resource_type="subscription",
                    resource_id=str(params.get("resource_id", f"sub-{vendor_id}")),
                    proposed_parameters={"target_seats": int(target_seats_override)},
                    context_data={"reason": "usage_analysis_proposal"},
                    rationale="Requested seat modification routed through Policy Decision Engine.",
                )
            )
        elif lic is not None and lic.potential_seat_reduction > 0:
            floor = lic.effective_seat_floor
            purchased = lic.contractual_purchased_seats or latest.purchased_seats
            proposed_target = max(floor, purchased - lic.potential_seat_reduction)
            proposed.append(
                ProposedAction(
                    action_type="SEAT_MODIFICATION",
                    actor_id=self.agent_id,
                    vendor_id=vendor_id,
                    resource_type="subscription",
                    resource_id=str(params.get("resource_id", f"sub-{vendor_id}")),
                    proposed_parameters={"target_seats": proposed_target},
                    context_data={
                        "reason": "license_rightsizing",
                        "reducible_seats": lic.potential_seat_reduction,
                    },
                    rationale=(
                        f"Identified {lic.potential_seat_reduction} reducible seats above "
                        f"minimum contractual floor ({floor})."
                    ),
                )
            )

        return AgentResult(
            task_id=uuid4(),
            tenant_id=context.tenant_id,
            agent_id=self.agent_id,
            status="SUCCEEDED",
            structured_result={
                "vendor_id": str(vendor_id),
                "purchased_seats": (
                    lic.contractual_purchased_seats if lic else latest.purchased_seats
                ),
                "active_users": latest.active_users,
                "minimum_seat_commitment": lic.contractual_min_seats if lic else None,
                "reducible_seats": lic.potential_seat_reduction if lic else 0,
                "confirmed_savings_minor": lic.confirmed_savings_minor if lic else None,
            },
            evidence_references=evidence,
            confidence=0.92,
            warnings=[f.message for f in recon.findings],
            proposed_actions=proposed,
            created_at=now,
        )


class RenewalAnalysisAgent:
    """Bounded agent: analyzes validated renewal dates, notice periods, and deadlines."""

    agent_id = "renewal_agent"

    def run(
        self,
        *,
        session: Session,
        context: AuthenticatedContext,
        vendor_id: UUID | None,
        params: dict[str, Any],
    ) -> AgentResult:
        now = datetime.now(UTC)
        validated, _ = _load_validated_vendor_obligations(
            session,
            context.tenant_id,
            vendor_id,
            obligation_types=("RENEWAL_DATE", "RENEWAL_NOTICE_PERIOD", "RENEWAL_CONDITION"),
        )
        if not validated:
            return AgentResult(
                task_id=uuid4(),
                tenant_id=context.tenant_id,
                agent_id=self.agent_id,
                status="INSUFFICIENT_EVIDENCE",
                structured_result={},
                evidence_references=[],
                confidence=0.2,
                warnings=["No validated renewal or notice-period obligations found."],
                proposed_actions=[],
                created_at=now,
            )

        evidence = [_obligation_to_evidence(ob) for ob in validated]
        notice_days: int | None = None
        renewal_date_str: str | None = None
        for ob in validated:
            norm = ob.normalized_value or {}
            if ob.obligation_type in {"RENEWAL_NOTICE_PERIOD", "NOTICE_PERIOD"} and isinstance(
                norm.get("days"), int
            ):
                notice_days = norm["days"]
            if ob.obligation_type == "RENEWAL_DATE" and norm.get("date"):
                renewal_date_str = str(norm["date"])

        proposed: list[ProposedAction] = []
        if params.get("propose_renewal_notice"):
            ref_date_raw = params.get("reference_date")
            ref_date = date.fromisoformat(str(ref_date_raw)) if ref_date_raw else now.date()
            proposed.append(
                ProposedAction(
                    action_type="RENEWAL_NOTICE",
                    actor_id=self.agent_id,
                    vendor_id=vendor_id,
                    resource_type="contract",
                    resource_id=str(params.get("resource_id", validated[0].document_id)),
                    proposed_parameters={"notice_date": ref_date.isoformat()},
                    context_data={"renewal_date": renewal_date_str, "notice_days": notice_days},
                    rationale=(
                        "Proposed non-renewal / renewal notice gated by Policy Decision Engine."
                    ),
                )
            )

        return AgentResult(
            task_id=uuid4(),
            tenant_id=context.tenant_id,
            agent_id=self.agent_id,
            status="SUCCEEDED",
            structured_result={
                "renewal_date": renewal_date_str,
                "notice_days": notice_days,
                "obligation_count": len(validated),
            },
            evidence_references=evidence,
            confidence=0.9,
            warnings=[],
            proposed_actions=proposed,
            created_at=now,
        )


class SLAAnalysisAgent:
    """Bounded agent: evaluates potential SLA breaches against validated SLA obligations."""

    agent_id = "sla_agent"

    def run(
        self,
        *,
        session: Session,
        context: AuthenticatedContext,
        vendor_id: UUID | None,
        params: dict[str, Any],
    ) -> AgentResult:
        now = datetime.now(UTC)
        validated, _ = _load_validated_vendor_obligations(
            session,
            context.tenant_id,
            vendor_id,
            obligation_types=("SLA_COMMITMENT", "SLA_THRESHOLD"),
        )
        if not validated:
            return AgentResult(
                task_id=uuid4(),
                tenant_id=context.tenant_id,
                agent_id=self.agent_id,
                status="INSUFFICIENT_EVIDENCE",
                structured_result={},
                evidence_references=[],
                confidence=0.2,
                warnings=["No validated SLA_THRESHOLD obligations found."],
                proposed_actions=[],
                created_at=now,
            )

        evidence = [_obligation_to_evidence(ob) for ob in validated]
        sla_ob = validated[0]
        sla_norm = sla_ob.normalized_value or {}
        threshold_raw = sla_norm.get("uptime_percent") or sla_norm.get("percentage")
        observed_raw = params.get("observed_uptime_pct")
        if threshold_raw is None or observed_raw is None:
            return AgentResult(
                task_id=uuid4(),
                tenant_id=context.tenant_id,
                agent_id=self.agent_id,
                status="INSUFFICIENT_EVIDENCE",
                structured_result={"threshold_pct": threshold_raw, "observed_pct": observed_raw},
                evidence_references=evidence,
                confidence=0.4,
                warnings=["Missing threshold or observed_uptime_pct for SLA evaluation."],
                proposed_actions=[],
                created_at=now,
            )

        threshold = Decimal(str(threshold_raw))
        observed = Decimal(str(observed_raw))
        breached = observed < threshold

        proposed: list[ProposedAction] = []
        if breached:
            proposed.append(
                ProposedAction(
                    action_type="SLA_CREDIT_CLAIM",
                    actor_id=self.agent_id,
                    vendor_id=vendor_id,
                    resource_type="sla_claim",
                    resource_id=str(params.get("resource_id", f"sla-{sla_ob.document_id}")),
                    proposed_parameters={"observed_uptime_pct": float(observed)},
                    context_data={"contract_threshold_pct": float(threshold)},
                    rationale=f"Observed uptime {observed}% below contractual SLA {threshold}%.",
                )
            )

        return AgentResult(
            task_id=uuid4(),
            tenant_id=context.tenant_id,
            agent_id=self.agent_id,
            status="SUCCEEDED",
            structured_result={
                "threshold_pct": float(threshold),
                "observed_pct": float(observed),
                "breached": breached,
            },
            evidence_references=evidence,
            confidence=0.95,
            warnings=[f"SLA breach detected: {observed}% < {threshold}%"] if breached else [],
            proposed_actions=proposed,
            created_at=now,
        )
