"""Policy Engine lifecycle service: compilation, versioning, approval, activation."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.document import Document
from app.database.models.obligation import ContractObligation
from app.database.models.policy import Policy, PolicyVersion
from app.database.tenant_scope import TenantScopedRepository
from app.modules.policy_engine.compiler import (
    COMPILER_VERSION,
    PolicyCompilationError,
    compile_obligation_deterministically,
)


class PolicyServiceError(Exception):
    """Typed domain error for policy compilation and lifecycle transitions."""

    def __init__(self, message: str, *, status_code: int, code: str = "POLICY_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class PolicyService:
    """Manages deterministic compilation and human-gated policy version lifecycles."""

    def __init__(self, *, session: Session, context: AuthenticatedContext) -> None:
        self._session = session
        self._context = context
        self._policy_repo = TenantScopedRepository(session=session, model=Policy, context=context)
        self._version_repo = TenantScopedRepository(
            session=session, model=PolicyVersion, context=context
        )

    def compile_obligation(
        self,
        obligation_id: UUID,
        *,
        effective_from: date | None = None,
        effective_until: date | None = None,
    ) -> PolicyVersion:
        """Compile a VALIDATED, active obligation into a new PENDING_APPROVAL PolicyVersion."""
        obligation = self._session.execute(
            select(ContractObligation).where(
                ContractObligation.id == obligation_id,
                ContractObligation.tenant_id == self._context.tenant_id,
            )
        ).scalar_one_or_none()
        if obligation is None:
            raise PolicyServiceError(
                f"Obligation '{obligation_id}' not found",
                status_code=404,
                code="OBLIGATION_NOT_FOUND",
            )

        try:
            compiled = compile_obligation_deterministically(obligation)
        except PolicyCompilationError as exc:
            raise PolicyServiceError(
                exc.message, status_code=exc.status_code, code=exc.code
            ) from exc

        resolved_from = effective_from or compiled.inferred_effective_from
        resolved_until = effective_until or compiled.inferred_effective_until
        if (
            resolved_from is not None
            and resolved_until is not None
            and resolved_until < resolved_from
        ):
            raise PolicyServiceError(
                "effective_until cannot be earlier than effective_from",
                status_code=422,
                code="INVALID_EFFECTIVE_DATES",
            )

        doc = self._session.execute(
            select(Document).where(
                Document.id == obligation.document_id,
                Document.tenant_id == self._context.tenant_id,
            )
        ).scalar_one()

        policy_key = f"{obligation.id}:{compiled.policy_type}"
        now = datetime.now(UTC)

        try:
            policy = self._session.execute(
                select(Policy)
                .where(
                    Policy.tenant_id == self._context.tenant_id,
                    Policy.policy_key == policy_key,
                )
                .with_for_update(nowait=True)
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
        except OperationalError as exc:
            self._session.rollback()
            raise PolicyServiceError(
                "Policy is currently locked by another compilation or lifecycle operation",
                status_code=409,
                code="POLICY_LOCKED",
            ) from exc

        if policy is None:
            version_num = 1
            policy = Policy(
                tenant_id=self._context.tenant_id,
                vendor_id=doc.vendor_id,
                policy_type=compiled.policy_type,
                policy_key=policy_key,
                status="PENDING_APPROVAL",
                latest_version_num=1,
            )
            self._policy_repo.add(policy)
        else:
            version_num = policy.latest_version_num + 1
            policy.latest_version_num = version_num
            # Keep ACTIVE status if an active version exists; else mark PENDING_APPROVAL.
            if policy.active_version_id is None:
                policy.status = "PENDING_APPROVAL"

        metadata = {
            "compiler_version": COMPILER_VERSION,
            "source_obligation_type": obligation.obligation_type,
            "source_obligation_version": obligation.version,
            "source_attribution": obligation.source_attribution,
            "source_extraction_method": obligation.source_extraction_method,
            "evidence_text": obligation.evidence_text,
            "confidence_score": obligation.confidence_score,
            "validated_by_user_id": (
                str(obligation.validated_by_user_id) if obligation.validated_by_user_id else None
            ),
            "validated_at": (
                obligation.validated_at.isoformat() if obligation.validated_at else None
            ),
        }

        version = PolicyVersion(
            tenant_id=self._context.tenant_id,
            policy_id=policy.id,
            version_num=version_num,
            source_obligation_id=obligation.id,
            source_document_id=obligation.document_id,
            source_page_number=obligation.page_number,
            vendor_id=doc.vendor_id,
            policy_type=compiled.policy_type,
            status="PENDING_APPROVAL",
            parameters_json=compiled.parameters_json,
            effective_from=resolved_from,
            effective_until=resolved_until,
            compilation_metadata=metadata,
            compiled_by_user_id=self._context.user_id,
            compiled_at=now,
        )
        self._version_repo.add(version)
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            raise PolicyServiceError(
                "Policy is currently locked by another compilation or lifecycle operation",
                status_code=409,
                code="POLICY_LOCKED",
            ) from exc
        return version

    def list_policies(
        self,
        *,
        vendor_id: UUID | None = None,
        policy_type: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Policy], int]:
        stmt = select(Policy).where(Policy.tenant_id == self._context.tenant_id)
        if vendor_id is not None:
            stmt = stmt.where(Policy.vendor_id == vendor_id)
        if policy_type is not None:
            stmt = stmt.where(Policy.policy_type == policy_type)
        if status is not None:
            stmt = stmt.where(Policy.status == status)
        all_rows = list(
            self._session.execute(stmt.order_by(Policy.created_at.desc())).scalars().all()
        )
        return all_rows[offset : offset + limit], len(all_rows)

    def get_policy_with_versions(self, policy_id: UUID) -> tuple[Policy, list[PolicyVersion]]:
        policy = self._policy_repo.get_by_id(policy_id)
        if policy is None:
            raise PolicyServiceError(
                f"Policy '{policy_id}' not found",
                status_code=404,
                code="POLICY_NOT_FOUND",
            )
        versions = list(
            self._session.execute(
                select(PolicyVersion)
                .where(
                    PolicyVersion.tenant_id == self._context.tenant_id,
                    PolicyVersion.policy_id == policy.id,
                )
                .order_by(PolicyVersion.version_num.desc())
            )
            .scalars()
            .all()
        )
        return policy, versions

    def _lock_policy_and_version(
        self, policy_id: UUID, version_id: UUID
    ) -> tuple[Policy, PolicyVersion]:
        try:
            policy = self._session.execute(
                select(Policy)
                .where(
                    Policy.id == policy_id,
                    Policy.tenant_id == self._context.tenant_id,
                )
                .with_for_update(nowait=True)
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
        except OperationalError as exc:
            self._session.rollback()
            raise PolicyServiceError(
                "Policy is currently locked by another lifecycle transition",
                status_code=409,
                code="POLICY_LOCKED",
            ) from exc

        if policy is None:
            raise PolicyServiceError(
                f"Policy '{policy_id}' not found",
                status_code=404,
                code="POLICY_NOT_FOUND",
            )

        version = self._session.execute(
            select(PolicyVersion).where(
                PolicyVersion.id == version_id,
                PolicyVersion.policy_id == policy.id,
                PolicyVersion.tenant_id == self._context.tenant_id,
            )
        ).scalar_one_or_none()
        if version is None:
            self._session.rollback()
            raise PolicyServiceError(
                f"PolicyVersion '{version_id}' not found for policy '{policy_id}'",
                status_code=404,
                code="POLICY_VERSION_NOT_FOUND",
            )
        return policy, version

    def approve_version(
        self, policy_id: UUID, version_id: UUID, *, review_notes: str | None = None
    ) -> PolicyVersion:
        policy, version = self._lock_policy_and_version(policy_id, version_id)
        if version.status not in {"DRAFT", "PENDING_APPROVAL"}:
            self._session.rollback()
            raise PolicyServiceError(
                f"Cannot approve policy version in status '{version.status}'",
                status_code=422,
                code="INVALID_POLICY_TRANSITION",
            )

        now = datetime.now(UTC)
        version.status = "APPROVED"
        version.approved_by_user_id = self._context.user_id
        version.approved_at = now
        if review_notes is not None:
            version.review_notes = review_notes.strip() or None
        if policy.active_version_id is None:
            policy.status = "APPROVED"

        self._session.commit()
        return version

    def activate_version(
        self, policy_id: UUID, version_id: UUID, *, review_notes: str | None = None
    ) -> PolicyVersion:
        policy, version = self._lock_policy_and_version(policy_id, version_id)
        if version.status != "APPROVED":
            self._session.rollback()
            raise PolicyServiceError(
                "Only APPROVED policy versions can be activated",
                status_code=422,
                code="POLICY_VERSION_NOT_APPROVED",
            )

        if policy.active_version_id is not None and policy.active_version_id != version.id:
            prev_active = self._session.execute(
                select(PolicyVersion).where(
                    PolicyVersion.id == policy.active_version_id,
                    PolicyVersion.tenant_id == self._context.tenant_id,
                )
            ).scalar_one_or_none()
            if prev_active is not None and prev_active.status == "ACTIVE":
                prev_active.status = "SUPERSEDED"

        now = datetime.now(UTC)
        version.status = "ACTIVE"
        version.activated_by_user_id = self._context.user_id
        version.activated_at = now
        if review_notes is not None:
            version.review_notes = review_notes.strip() or None

        policy.status = "ACTIVE"
        policy.active_version_id = version.id

        self._session.commit()
        return version

    def reject_version(
        self, policy_id: UUID, version_id: UUID, *, review_notes: str | None = None
    ) -> PolicyVersion:
        policy, version = self._lock_policy_and_version(policy_id, version_id)
        if version.status not in {"DRAFT", "PENDING_APPROVAL"}:
            self._session.rollback()
            raise PolicyServiceError(
                f"Cannot reject policy version in status '{version.status}'",
                status_code=422,
                code="INVALID_POLICY_TRANSITION",
            )

        version.status = "REJECTED"
        if review_notes is not None:
            version.review_notes = review_notes.strip() or None
        if policy.active_version_id is None:
            policy.status = "INACTIVE"

        self._session.commit()
        return version

    def deactivate_policy(
        self, policy_id: UUID, *, review_notes: str | None = None
    ) -> tuple[Policy, list[PolicyVersion]]:
        try:
            policy = self._session.execute(
                select(Policy)
                .where(
                    Policy.id == policy_id,
                    Policy.tenant_id == self._context.tenant_id,
                )
                .with_for_update(nowait=True)
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
        except OperationalError as exc:
            self._session.rollback()
            raise PolicyServiceError(
                "Policy is currently locked by another lifecycle transition",
                status_code=409,
                code="POLICY_LOCKED",
            ) from exc

        if policy is None:
            raise PolicyServiceError(
                f"Policy '{policy_id}' not found",
                status_code=404,
                code="POLICY_NOT_FOUND",
            )
        if policy.status != "ACTIVE" or policy.active_version_id is None:
            self._session.rollback()
            raise PolicyServiceError(
                "Only ACTIVE policies can be deactivated",
                status_code=422,
                code="INVALID_POLICY_TRANSITION",
            )

        active_ver = self._session.execute(
            select(PolicyVersion).where(
                PolicyVersion.id == policy.active_version_id,
                PolicyVersion.tenant_id == self._context.tenant_id,
            )
        ).scalar_one()
        now = datetime.now(UTC)
        active_ver.status = "INACTIVE"
        active_ver.deactivated_by_user_id = self._context.user_id
        active_ver.deactivated_at = now
        if review_notes is not None:
            active_ver.review_notes = review_notes.strip() or None

        policy.status = "INACTIVE"
        policy.active_version_id = None
        self._session.commit()
        return self.get_policy_with_versions(policy.id)
