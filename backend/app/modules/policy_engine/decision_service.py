"""Deterministic Policy Decision service: evaluates active policies & records decisions."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.policy import Policy, PolicyDecision, PolicyVersion
from app.database.models.vendor import Vendor
from app.database.tenant_scope import TenantScopedRepository
from app.modules.policy_engine.decision_engine import evaluate_policies_deterministically
from app.modules.policy_engine.schemas import ActionType, ActorType


class DecisionServiceError(Exception):
    """Typed domain error for policy decision evaluation and retrieval."""

    def __init__(self, message: str, *, status_code: int, code: str = "DECISION_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def _compute_input_digest(
    *,
    tenant_id: UUID,
    vendor_id: UUID | None,
    action_type: str,
    proposed_parameters: dict[str, Any],
    context_data: dict[str, Any],
    active_versions: list[PolicyVersion],
    evaluation_date: date,
) -> str:
    canonical = {
        "tenant_id": str(tenant_id),
        "vendor_id": str(vendor_id) if vendor_id else None,
        "action_type": action_type,
        "proposed_parameters": proposed_parameters,
        "context_data": context_data,
        "evaluation_date": evaluation_date.isoformat(),
        "policy_versions": sorted(
            [(str(v.policy_id), str(v.id), v.version_num) for v in active_versions]
        ),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class PolicyDecisionService:
    """Evaluates proposed actions deterministically and stores immutable PolicyDecisions."""

    def __init__(self, *, session: Session, context: AuthenticatedContext) -> None:
        self._session = session
        self._context = context
        self._vendor_repo = TenantScopedRepository(session=session, model=Vendor, context=context)
        self._decision_repo = TenantScopedRepository(
            session=session, model=PolicyDecision, context=context
        )

    def evaluate_action(
        self,
        *,
        actor_id: str,
        actor_type: ActorType,
        action_type: ActionType,
        vendor_id: UUID | None,
        resource_type: str,
        resource_id: str,
        proposed_parameters: dict[str, Any],
        context_data: dict[str, Any],
        evaluation_date: date | None = None,
    ) -> PolicyDecision:
        """Evaluate active approved policies for vendor and persist an immutable decision."""
        if vendor_id is not None:
            vendor = self._vendor_repo.get_by_id(vendor_id)
            if vendor is None:
                raise DecisionServiceError(
                    f"Vendor '{vendor_id}' not found",
                    status_code=404,
                    code="VENDOR_NOT_FOUND",
                )

        eval_date = evaluation_date or datetime.now(UTC).date()
        active_versions: list[PolicyVersion] = []
        if vendor_id is not None:
            active_versions = list(
                self._session.execute(
                    select(PolicyVersion)
                    .join(Policy, Policy.active_version_id == PolicyVersion.id)
                    .where(
                        Policy.tenant_id == self._context.tenant_id,
                        Policy.vendor_id == vendor_id,
                        Policy.status == "ACTIVE",
                        PolicyVersion.tenant_id == self._context.tenant_id,
                        PolicyVersion.status == "ACTIVE",
                    )
                )
                .scalars()
                .all()
            )

        result = evaluate_policies_deterministically(
            action_type=action_type,
            vendor_id_present=vendor_id is not None,
            proposed_parameters=proposed_parameters,
            context_data=context_data,
            active_versions=active_versions,
            evaluation_date=eval_date,
        )

        digest = _compute_input_digest(
            tenant_id=self._context.tenant_id,
            vendor_id=vendor_id,
            action_type=action_type,
            proposed_parameters=proposed_parameters,
            context_data=context_data,
            active_versions=active_versions,
            evaluation_date=eval_date,
        )

        now = datetime.now(UTC)
        decision = PolicyDecision(
            tenant_id=self._context.tenant_id,
            vendor_id=vendor_id,
            actor_id=actor_id.strip(),
            actor_type=actor_type,
            action_type=action_type,
            resource_type=resource_type.strip(),
            resource_id=resource_id.strip(),
            request_payload_json={
                "proposed_parameters": proposed_parameters,
                "context_data": context_data,
                "evaluation_date": eval_date.isoformat(),
            },
            input_digest=digest,
            outcome=result.outcome,
            reason_codes=result.reason_codes,
            evaluated_policies_json=result.evaluated_policies,
            matched_conditions_json=result.matched_conditions,
            evidence_references_json=result.evidence_references,
            evaluated_at=now,
        )
        self._decision_repo.add(decision)
        self._session.commit()
        return decision

    def get_decision(self, decision_id: UUID) -> PolicyDecision:
        decision = self._decision_repo.get_by_id(decision_id)
        if decision is None:
            raise DecisionServiceError(
                f"PolicyDecision '{decision_id}' not found",
                status_code=404,
                code="DECISION_NOT_FOUND",
            )
        return decision

    def list_decisions(
        self,
        *,
        vendor_id: UUID | None = None,
        action_type: str | None = None,
        outcome: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[PolicyDecision], int]:
        stmt = select(PolicyDecision).where(PolicyDecision.tenant_id == self._context.tenant_id)
        if vendor_id is not None:
            stmt = stmt.where(PolicyDecision.vendor_id == vendor_id)
        if action_type is not None:
            stmt = stmt.where(PolicyDecision.action_type == action_type)
        if outcome is not None:
            stmt = stmt.where(PolicyDecision.outcome == outcome)
        all_rows = list(
            self._session.execute(stmt.order_by(PolicyDecision.evaluated_at.desc())).scalars().all()
        )
        return all_rows[offset : offset + limit], len(all_rows)
