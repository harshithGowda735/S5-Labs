"""Phase 9: Independent Execution Verification, UNKNOWN Reconciliation & Evidence Lineage."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.approval import ApprovalRequest
from app.database.models.audit import AuditEvent
from app.database.models.authorization_token import AuthorizationTokenRecord
from app.database.models.document import Document
from app.database.models.execution import (
    ExecutionEvent,
    ExecutionRecord,
    VerificationRecord,
)
from app.database.models.obligation import ContractObligation
from app.database.models.policy import Policy, PolicyDecision, PolicyVersion
from app.database.tenant_scope import TenantScopedRepository
from app.modules.audit.service import AuditLedgerService, sanitize_audit_payload
from app.modules.authorization.tokens import compute_canonical_sha256
from app.modules.execution_gateway.adapters import (
    AdapterInvocationContext,
    AdapterRegistry,
)


class VerificationServiceError(Exception):
    """Typed domain error for execution verification and reconciliation."""

    def __init__(self, message: str, *, status_code: int, code: str = "VERIFICATION_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class VerificationService:
    """Performs independent read-back verification, UNKNOWN reconciliation, and lineage queries."""

    def __init__(
        self,
        *,
        session: Session,
        context: AuthenticatedContext,
        adapter_registry: AdapterRegistry,
    ) -> None:
        self._session = session
        self._context = context
        self._adapter_registry = adapter_registry
        self._exec_repo = TenantScopedRepository(
            session=session, model=ExecutionRecord, context=context
        )
        self._audit = AuditLedgerService(session=session, context=context)

    def _run_independent_readback(
        self,
        *,
        record: ExecutionRecord,
        expected_payload: dict[str, Any],
        verification_method: str,
        verified_by_actor_id: str,
    ) -> VerificationRecord:
        adapter = self._adapter_registry.resolve(record.action_type)
        if adapter is None or not adapter.supports_verification:
            raise VerificationServiceError(
                f"Adapter for '{record.action_type}' does not support read-back verification.",
                status_code=422,
                code="VERIFICATION_UNSUPPORTED",
            )

        now = datetime.now(UTC)
        ctx = AdapterInvocationContext(
            execution_id=record.id,
            tenant_id=record.tenant_id,
            vendor_id=record.vendor_id,
            action_type=record.action_type,
            resource_type=record.resource_type,
            resource_id=record.resource_id,
            payload=expected_payload,
            context_data={},
            idempotency_key=record.idempotency_key,
        )
        readback_data: dict[str, Any]
        try:
            verif_res = adapter.read_back(ctx, record.external_reference)
            verif_status = verif_res.verification_status
            readback_data = sanitize_audit_payload(verif_res.readback_data)
            mismatch_details = verif_res.mismatch_details
        except Exception as exc:
            verif_status = "FAILED"
            readback_data = {}
            mismatch_details = f"Read-back verification failed: {exc}"

        evidence = {
            "execution_id": str(record.id),
            "execution_status_at_verification": record.status,
            "expected_payload_hash": record.payload_hash,
            "external_reference": record.external_reference,
            "adapter_name": adapter.adapter_name,
            "verification_method": verification_method,
            "observed_outcome": verif_status,
        }

        verif_record = VerificationRecord(
            tenant_id=self._context.tenant_id,
            execution_id=record.id,
            adapter_name=adapter.adapter_name,
            verification_method=verification_method,
            verification_status=verif_status,
            readback_json=readback_data,
            evidence_json=evidence,
            mismatch_details=mismatch_details,
            verified_by_actor_id=verified_by_actor_id,
            verified_at=now,
        )
        self._session.add(verif_record)
        record.verification_status = verif_status

        event_type = (
            "VERIFIED"
            if verif_status in {"PROVEN", "VERIFIED"}
            else (
                "VERIFICATION_MISMATCH"
                if verif_status in {"MISMATCH", "INCONCLUSIVE"}
                else "VERIFICATION_FAILED"
            )
        )
        self._session.add(
            ExecutionEvent(
                tenant_id=self._context.tenant_id,
                execution_id=record.id,
                event_type=event_type,
                actor_id=verified_by_actor_id,
                details_json={
                    "verification_method": verification_method,
                    "verification_status": verif_status,
                    "mismatch_details": mismatch_details,
                },
                occurred_at=now,
            )
        )

        audit_event_type = (
            "EXECUTION_RECONCILED"
            if verification_method == "RECONCILIATION_READ_BACK"
            else "VERIFICATION_RECORDED"
        )
        self._audit.append_event(
            actor_id=verified_by_actor_id,
            event_type=audit_event_type,
            entity_type="VERIFICATION",
            entity_id=str(record.id),
            payload={
                "execution_id": str(record.id),
                "execution_status": record.status,
                "verification_status": verif_status,
                "verification_method": verification_method,
                "evidence": evidence,
                "mismatch_details": mismatch_details,
            },
            occurred_at=now,
        )
        self._session.commit()
        self._session.refresh(record)
        self._session.refresh(verif_record)
        return verif_record

    def verify_execution(
        self,
        *,
        execution_id: UUID,
        expected_payload: dict[str, Any] | None = None,
        verified_by_actor_id: str | None = None,
    ) -> VerificationRecord:
        """Independently verify an execution using adapter read-back."""
        record = self._exec_repo.get_by_id(execution_id)
        if record is None:
            raise VerificationServiceError(
                f"ExecutionRecord '{execution_id}' not found",
                status_code=404,
                code="EXECUTION_NOT_FOUND",
            )
        payload_to_check = expected_payload if expected_payload is not None else {}
        if compute_canonical_sha256(payload_to_check) != record.payload_hash:
            if expected_payload is None:
                raise VerificationServiceError(
                    "expected_payload is required for read-back verification.",
                    status_code=422,
                    code="EXPECTED_PAYLOAD_REQUIRED",
                )
            raise VerificationServiceError(
                "Provided expected_payload does not match execution payload_hash.",
                status_code=422,
                code="PAYLOAD_HASH_MISMATCH",
            )
        actor = verified_by_actor_id or str(self._context.user_id)
        return self._run_independent_readback(
            record=record,
            expected_payload=payload_to_check,
            verification_method="ADAPTER_READ_BACK",
            verified_by_actor_id=actor,
        )

    def reconcile_unknown_execution(
        self,
        *,
        execution_id: UUID,
        expected_payload: dict[str, Any],
        verified_by_actor_id: str | None = None,
    ) -> VerificationRecord:
        """Reconcile an UNKNOWN execution outcome using read-back ONLY (never re-executes)."""
        record = self._exec_repo.get_by_id(execution_id)
        if record is None:
            raise VerificationServiceError(
                f"ExecutionRecord '{execution_id}' not found",
                status_code=404,
                code="EXECUTION_NOT_FOUND",
            )
        if record.status != "UNKNOWN":
            raise VerificationServiceError(
                f"Only UNKNOWN executions can be reconciled (got status='{record.status}').",
                status_code=409,
                code="EXECUTION_NOT_UNKNOWN",
            )
        if compute_canonical_sha256(expected_payload) != record.payload_hash:
            raise VerificationServiceError(
                "Provided expected_payload does not match execution payload_hash.",
                status_code=422,
                code="PAYLOAD_HASH_MISMATCH",
            )
        actor = verified_by_actor_id or str(self._context.user_id)
        return self._run_independent_readback(
            record=record,
            expected_payload=expected_payload,
            verification_method="RECONCILIATION_READ_BACK",
            verified_by_actor_id=actor,
        )

    def get_execution_lineage(self, execution_id: UUID) -> dict[str, Any]:
        """Trace Obligation -> Policy -> Decision -> Approval -> Token -> Exec -> Audit."""
        record = self._exec_repo.get_by_id(execution_id)
        if record is None:
            raise VerificationServiceError(
                f"ExecutionRecord '{execution_id}' not found",
                status_code=404,
                code="EXECUTION_NOT_FOUND",
            )

        verifs = list(
            self._session.execute(
                select(VerificationRecord)
                .where(
                    VerificationRecord.tenant_id == self._context.tenant_id,
                    VerificationRecord.execution_id == record.id,
                )
                .order_by(VerificationRecord.verified_at.asc())
            )
            .scalars()
            .all()
        )
        token_rec = self._session.execute(
            select(AuthorizationTokenRecord).where(
                AuthorizationTokenRecord.tenant_id == self._context.tenant_id,
                AuthorizationTokenRecord.id == record.authorization_id,
            )
        ).scalar_one_or_none()
        approval_rec = (
            self._session.execute(
                select(ApprovalRequest).where(
                    ApprovalRequest.tenant_id == self._context.tenant_id,
                    ApprovalRequest.id == record.approval_id,
                )
            ).scalar_one_or_none()
            if record.approval_id is not None
            else None
        )
        decision_rec = self._session.execute(
            select(PolicyDecision).where(
                PolicyDecision.tenant_id == self._context.tenant_id,
                PolicyDecision.id == record.decision_id,
            )
        ).scalar_one_or_none()

        policies_out: list[dict[str, Any]] = []
        obligation_ids: set[UUID] = set()
        if decision_rec is not None:
            for entry in decision_rec.evaluated_policies_json:
                pid_raw = entry.get("policy_id")
                vid_raw = entry.get("policy_version_id")
                if not pid_raw or not vid_raw:
                    continue
                pid = UUID(str(pid_raw))
                vid = UUID(str(vid_raw))
                pol = self._session.execute(
                    select(Policy).where(
                        Policy.id == pid, Policy.tenant_id == self._context.tenant_id
                    )
                ).scalar_one_or_none()
                ver = self._session.execute(
                    select(PolicyVersion).where(
                        PolicyVersion.id == vid,
                        PolicyVersion.tenant_id == self._context.tenant_id,
                    )
                ).scalar_one_or_none()
                if pol is not None and ver is not None:
                    policies_out.append(
                        {
                            "policy_id": str(pol.id),
                            "policy_type": pol.policy_type,
                            "policy_status": pol.status,
                            "policy_version_id": str(ver.id),
                            "version_num": ver.version_num,
                            "source_obligation_id": str(ver.source_obligation_id),
                        }
                    )
                    obligation_ids.add(ver.source_obligation_id)

        obligations_out: list[dict[str, Any]] = []
        doc_ids: set[UUID] = set()
        if obligation_ids:
            obs = list(
                self._session.execute(
                    select(ContractObligation).where(
                        ContractObligation.tenant_id == self._context.tenant_id,
                        ContractObligation.id.in_(obligation_ids),
                    )
                )
                .scalars()
                .all()
            )
            for ob in obs:
                obligations_out.append(
                    {
                        "id": str(ob.id),
                        "document_id": str(ob.document_id),
                        "page_number": ob.page_number,
                        "obligation_type": ob.obligation_type,
                        "validation_status": ob.validation_status,
                        "evidence_text": ob.evidence_text,
                    }
                )
                doc_ids.add(ob.document_id)

        documents_out: list[dict[str, Any]] = []
        if doc_ids:
            docs = list(
                self._session.execute(
                    select(Document).where(
                        Document.tenant_id == self._context.tenant_id,
                        Document.id.in_(doc_ids),
                    )
                )
                .scalars()
                .all()
            )
            for doc in docs:
                documents_out.append(
                    {
                        "id": str(doc.id),
                        "original_filename": doc.original_filename,
                        "sha256_hash": doc.sha256_hash,
                    }
                )

        related_entity_ids = {
            str(record.id),
            str(record.authorization_id),
            str(record.decision_id),
        }
        if record.approval_id is not None:
            related_entity_ids.add(str(record.approval_id))

        audit_events = list(
            self._session.execute(
                select(AuditEvent)
                .where(
                    AuditEvent.tenant_id == self._context.tenant_id,
                    AuditEvent.entity_id.in_(related_entity_ids),
                )
                .order_by(AuditEvent.seq_num.asc())
            )
            .scalars()
            .all()
        )

        return {
            "execution": {
                "id": str(record.id),
                "status": record.status,
                "verification_status": record.verification_status,
                "action_type": record.action_type,
                "resource_type": record.resource_type,
                "resource_id": record.resource_id,
                "payload_hash": record.payload_hash,
                "adapter_name": record.adapter_name,
                "external_reference": record.external_reference,
            },
            "verification_records": [
                {
                    "id": str(v.id),
                    "verification_status": v.verification_status,
                    "verification_method": v.verification_method,
                    "readback_json": v.readback_json,
                    "evidence_json": v.evidence_json,
                    "mismatch_details": v.mismatch_details,
                    "verified_at": v.verified_at.isoformat(),
                }
                for v in verifs
            ],
            "authorization_token": (
                {
                    "authorization_id": str(token_rec.id),
                    "status": token_rec.status,
                    "key_id": token_rec.key_id,
                    "payload_hash": token_rec.payload_hash,
                    "issued_at": token_rec.issued_at.isoformat(),
                    "redeemed_at": (
                        token_rec.redeemed_at.isoformat() if token_rec.redeemed_at else None
                    ),
                }
                if token_rec is not None
                else None
            ),
            "approval": (
                {
                    "id": str(approval_rec.id),
                    "status": approval_rec.status,
                    "requester_user_id": str(approval_rec.requester_user_id),
                    "decided_by_user_id": (
                        str(approval_rec.decided_by_user_id)
                        if approval_rec.decided_by_user_id
                        else None
                    ),
                }
                if approval_rec is not None
                else None
            ),
            "decision": (
                {
                    "id": str(decision_rec.id),
                    "outcome": decision_rec.outcome,
                    "reason_codes": decision_rec.reason_codes,
                    "evaluated_at": decision_rec.evaluated_at.isoformat(),
                }
                if decision_rec is not None
                else None
            ),
            "policies": policies_out,
            "obligations": obligations_out,
            "documents": documents_out,
            "audit_events": audit_events,
        }
