"""Human Approval Workflow service with payload binding, expiry, and policy freshness."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.approval import ApprovalEvent, ApprovalRequest
from app.database.models.policy import Policy, PolicyDecision
from app.database.tenant_scope import TenantScopedRepository


class ApprovalServiceError(Exception):
    """Typed domain error for human approval workflow operations."""

    def __init__(self, message: str, *, status_code: int, code: str = "APPROVAL_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def compute_approval_payload_hash(
    *,
    tenant_id: UUID,
    decision_id: UUID,
    action_type: str,
    resource_type: str,
    resource_id: str,
    proposed_action: dict[str, Any],
    evaluated_policies: list[dict[str, Any]],
) -> str:
    """Compute canonical SHA-256 digest binding the approval to action & policy versions."""
    canonical = {
        "tenant_id": str(tenant_id),
        "decision_id": str(decision_id),
        "action_type": action_type,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "proposed_action": proposed_action,
        "evaluated_policies": sorted(
            [
                (
                    str(ep.get("policy_id")),
                    str(ep.get("policy_version_id")),
                    ep.get("version_num"),
                )
                for ep in evaluated_policies
            ]
        ),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class ApprovalService:
    """Manages human approval requests for STEP_UP decisions."""

    def __init__(self, *, session: Session, context: AuthenticatedContext) -> None:
        self._session = session
        self._context = context
        self._approval_repo = TenantScopedRepository(
            session=session, model=ApprovalRequest, context=context
        )
        self._event_repo = TenantScopedRepository(
            session=session, model=ApprovalEvent, context=context
        )

    def _verify_policy_versions_still_active(
        self, evaluated_policies: list[dict[str, Any]]
    ) -> None:
        """Ensure every policy version from the original decision is still ACTIVE."""
        if not evaluated_policies:
            raise ApprovalServiceError(
                "Decision has no evaluated active policy versions; fresh evaluation required.",
                status_code=409,
                code="POLICY_VERSION_STALE",
            )

        for entry in evaluated_policies:
            raw_pid = entry.get("policy_id")
            raw_vid = entry.get("policy_version_id")
            if not raw_pid or not raw_vid:
                raise ApprovalServiceError(
                    "Decision contains incomplete policy references; fresh evaluation required.",
                    status_code=409,
                    code="POLICY_VERSION_STALE",
                )
            pid = UUID(str(raw_pid))
            vid = UUID(str(raw_vid))
            policy = self._session.execute(
                select(Policy).where(
                    Policy.id == pid,
                    Policy.tenant_id == self._context.tenant_id,
                )
            ).scalar_one_or_none()
            if policy is None or policy.status != "ACTIVE" or policy.active_version_id != vid:
                raise ApprovalServiceError(
                    f"Policy '{pid}' has changed or been deactivated since the original decision; "
                    "a fresh policy evaluation is required.",
                    status_code=409,
                    code="POLICY_VERSION_STALE",
                )

    def create_approval_request(
        self,
        *,
        decision_id: UUID,
        expires_in_seconds: int = 3600,
        comment: str | None = None,
    ) -> tuple[ApprovalRequest, list[ApprovalEvent]]:
        """Create a payload-bound PENDING approval request for an eligible STEP_UP decision."""
        decision = self._session.execute(
            select(PolicyDecision).where(
                PolicyDecision.id == decision_id,
                PolicyDecision.tenant_id == self._context.tenant_id,
            )
        ).scalar_one_or_none()
        if decision is None:
            raise ApprovalServiceError(
                f"PolicyDecision '{decision_id}' not found",
                status_code=404,
                code="DECISION_NOT_FOUND",
            )

        if decision.outcome == "BLOCK":
            raise ApprovalServiceError(
                "BLOCK decisions cannot be overridden by human approval.",
                status_code=422,
                code="BLOCK_DECISION_CANNOT_BE_APPROVED",
            )
        if decision.outcome == "RETRIEVE_MORE":
            raise ApprovalServiceError(
                "RETRIEVE_MORE decisions require missing evidence, not human approval.",
                status_code=422,
                code="RETRIEVE_MORE_DECISION_CANNOT_BE_APPROVED",
            )
        if decision.outcome != "STEP_UP":
            raise ApprovalServiceError(
                f"Only STEP_UP decisions require approval (got '{decision.outcome}').",
                status_code=422,
                code="DECISION_NOT_ELIGIBLE_FOR_APPROVAL",
            )

        self._verify_policy_versions_still_active(decision.evaluated_policies_json)

        existing = self._session.execute(
            select(ApprovalRequest).where(
                ApprovalRequest.tenant_id == self._context.tenant_id,
                ApprovalRequest.decision_id == decision.id,
                ApprovalRequest.status.in_(["PENDING", "APPROVED"]),
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ApprovalServiceError(
                f"An open or approved request already exists for decision '{decision.id}'",
                status_code=409,
                code="DUPLICATE_APPROVAL_REQUEST",
            )

        now = datetime.now(UTC)
        payload_hash = compute_approval_payload_hash(
            tenant_id=self._context.tenant_id,
            decision_id=decision.id,
            action_type=decision.action_type,
            resource_type=decision.resource_type,
            resource_id=decision.resource_id,
            proposed_action=decision.request_payload_json,
            evaluated_policies=decision.evaluated_policies_json,
        )

        approval = ApprovalRequest(
            tenant_id=self._context.tenant_id,
            decision_id=decision.id,
            vendor_id=decision.vendor_id,
            requester_user_id=self._context.user_id,
            actor_id=decision.actor_id,
            action_type=decision.action_type,
            resource_type=decision.resource_type,
            resource_id=decision.resource_id,
            payload_hash=payload_hash,
            proposed_action_json=dict(decision.request_payload_json),
            evaluated_policies_json=list(decision.evaluated_policies_json),
            evidence_references_json=list(decision.evidence_references_json),
            status="PENDING",
            expires_at=now + timedelta(seconds=expires_in_seconds),
        )
        try:
            self._approval_repo.add(approval)
            event = ApprovalEvent(
                tenant_id=self._context.tenant_id,
                approval_id=approval.id,
                decision_id=decision.id,
                event_type="REQUESTED",
                actor_user_id=self._context.user_id,
                comment=comment.strip() if comment and comment.strip() else None,
                payload_hash=payload_hash,
                occurred_at=now,
            )
            self._event_repo.add(event)
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            raise ApprovalServiceError(
                f"An open or approved request already exists for decision '{decision.id}'",
                status_code=409,
                code="DUPLICATE_APPROVAL_REQUEST",
            ) from exc

        return approval, [event]

    def _lock_pending_approval(self, approval_id: UUID) -> ApprovalRequest:
        try:
            approval = self._session.execute(
                select(ApprovalRequest)
                .where(
                    ApprovalRequest.id == approval_id,
                    ApprovalRequest.tenant_id == self._context.tenant_id,
                )
                .with_for_update(nowait=True)
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
        except OperationalError as exc:
            self._session.rollback()
            raise ApprovalServiceError(
                "Approval request is currently locked by a concurrent action",
                status_code=409,
                code="APPROVAL_LOCKED",
            ) from exc

        if approval is None:
            raise ApprovalServiceError(
                f"ApprovalRequest '{approval_id}' not found",
                status_code=404,
                code="APPROVAL_NOT_FOUND",
            )

        if approval.status != "PENDING":
            self._session.rollback()
            raise ApprovalServiceError(
                f"Cannot modify approval in status '{approval.status}'",
                status_code=409,
                code="INVALID_APPROVAL_TRANSITION",
            )

        now = datetime.now(UTC)
        if approval.expires_at <= now:
            approval.status = "EXPIRED"
            self._event_repo.add(
                ApprovalEvent(
                    tenant_id=self._context.tenant_id,
                    approval_id=approval.id,
                    decision_id=approval.decision_id,
                    event_type="EXPIRED",
                    actor_user_id=self._context.user_id,
                    comment="Approval request expired prior to decision.",
                    payload_hash=approval.payload_hash,
                    occurred_at=now,
                )
            )
            self._session.commit()
            raise ApprovalServiceError(
                "Approval request has expired",
                status_code=422,
                code="APPROVAL_EXPIRED",
            )

        return approval

    def approve_request(
        self,
        approval_id: UUID,
        *,
        payload_hash: str,
        comment: str,
    ) -> tuple[ApprovalRequest, list[ApprovalEvent]]:
        """Approve a PENDING request after self-approval, payload-hash, and policy checks."""
        cleaned_comment = comment.strip()
        if not cleaned_comment:
            raise ApprovalServiceError(
                "Approval comment is required",
                status_code=422,
                code="COMMENT_REQUIRED",
            )

        approval = self._lock_pending_approval(approval_id)

        if approval.requester_user_id == self._context.user_id:
            self._session.rollback()
            raise ApprovalServiceError(
                "Requester cannot approve their own approval request",
                status_code=403,
                code="SELF_APPROVAL_FORBIDDEN",
            )

        if payload_hash != approval.payload_hash:
            self._session.rollback()
            raise ApprovalServiceError(
                "payload_hash does not match the pending approval payload digest",
                status_code=409,
                code="PAYLOAD_HASH_MISMATCH",
            )

        try:
            self._verify_policy_versions_still_active(approval.evaluated_policies_json)
        except ApprovalServiceError:
            self._session.rollback()
            raise

        now = datetime.now(UTC)
        approval.status = "APPROVED"
        approval.decided_by_user_id = self._context.user_id
        approval.decided_at = now
        approval.decision_comment = cleaned_comment

        self._event_repo.add(
            ApprovalEvent(
                tenant_id=self._context.tenant_id,
                approval_id=approval.id,
                decision_id=approval.decision_id,
                event_type="APPROVED",
                actor_user_id=self._context.user_id,
                comment=cleaned_comment,
                payload_hash=approval.payload_hash,
                occurred_at=now,
            )
        )
        self._session.commit()
        return self.get_approval_with_events(approval.id)

    def reject_request(
        self, approval_id: UUID, *, comment: str
    ) -> tuple[ApprovalRequest, list[ApprovalEvent]]:
        """Reject a PENDING approval request with an explicit reason."""
        cleaned_comment = comment.strip()
        if not cleaned_comment:
            raise ApprovalServiceError(
                "Rejection comment is required",
                status_code=422,
                code="COMMENT_REQUIRED",
            )

        approval = self._lock_pending_approval(approval_id)
        now = datetime.now(UTC)
        approval.status = "REJECTED"
        approval.decided_by_user_id = self._context.user_id
        approval.decided_at = now
        approval.decision_comment = cleaned_comment

        self._event_repo.add(
            ApprovalEvent(
                tenant_id=self._context.tenant_id,
                approval_id=approval.id,
                decision_id=approval.decision_id,
                event_type="REJECTED",
                actor_user_id=self._context.user_id,
                comment=cleaned_comment,
                payload_hash=approval.payload_hash,
                occurred_at=now,
            )
        )
        self._session.commit()
        return self.get_approval_with_events(approval.id)

    def cancel_request(
        self, approval_id: UUID, *, comment: str | None = None
    ) -> tuple[ApprovalRequest, list[ApprovalEvent]]:
        """Cancel a PENDING approval request."""
        approval = self._lock_pending_approval(approval_id)
        now = datetime.now(UTC)
        cleaned_comment = comment.strip() if comment and comment.strip() else None
        approval.status = "CANCELLED"
        approval.decided_by_user_id = self._context.user_id
        approval.decided_at = now
        approval.decision_comment = cleaned_comment

        self._event_repo.add(
            ApprovalEvent(
                tenant_id=self._context.tenant_id,
                approval_id=approval.id,
                decision_id=approval.decision_id,
                event_type="CANCELLED",
                actor_user_id=self._context.user_id,
                comment=cleaned_comment,
                payload_hash=approval.payload_hash,
                occurred_at=now,
            )
        )
        self._session.commit()
        return self.get_approval_with_events(approval.id)

    def get_approval_with_events(
        self, approval_id: UUID
    ) -> tuple[ApprovalRequest, list[ApprovalEvent]]:
        approval = self._approval_repo.get_by_id(approval_id)
        if approval is None:
            raise ApprovalServiceError(
                f"ApprovalRequest '{approval_id}' not found",
                status_code=404,
                code="APPROVAL_NOT_FOUND",
            )
        events = list(
            self._session.execute(
                select(ApprovalEvent)
                .where(
                    ApprovalEvent.tenant_id == self._context.tenant_id,
                    ApprovalEvent.approval_id == approval.id,
                )
                .order_by(ApprovalEvent.occurred_at.asc())
            )
            .scalars()
            .all()
        )
        return approval, events

    def list_approvals(
        self,
        *,
        status: str | None = None,
        decision_id: UUID | None = None,
        vendor_id: UUID | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[ApprovalRequest], int]:
        stmt = select(ApprovalRequest).where(ApprovalRequest.tenant_id == self._context.tenant_id)
        if status is not None:
            stmt = stmt.where(ApprovalRequest.status == status)
        if decision_id is not None:
            stmt = stmt.where(ApprovalRequest.decision_id == decision_id)
        if vendor_id is not None:
            stmt = stmt.where(ApprovalRequest.vendor_id == vendor_id)
        all_rows = list(
            self._session.execute(stmt.order_by(ApprovalRequest.created_at.desc())).scalars().all()
        )
        return all_rows[offset : offset + limit], len(all_rows)
