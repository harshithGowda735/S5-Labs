"""Phase 8: Controlled Execution Gateway Service.

This service is the sole application component permitted to invoke execution adapters.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.execution import (
    ExecutionEvent,
    ExecutionRecord,
    VerificationRecord,
)
from app.database.tenant_scope import TenantScopedRepository
from app.modules.audit.service import AuditLedgerService, sanitize_audit_payload
from app.modules.authorization.token_service import (
    AuthorizationTokenError,
    AuthorizationTokenService,
)
from app.modules.authorization.tokens import compute_canonical_sha256
from app.modules.execution_gateway.adapters import (
    AdapterExecutionFailureError,
    AdapterInvocationContext,
    AdapterRegistry,
    AdapterUncertainOutcomeError,
    ExecutionAdapter,
)


class ExecutionGatewayError(Exception):
    """Typed domain error for Execution Gateway operations."""

    def __init__(self, message: str, *, status_code: int, code: str = "EXECUTION_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class ExecutionGatewayService:
    """Validates cryptographic authorization, enforces idempotency, and invokes adapters."""

    def __init__(
        self,
        *,
        session: Session,
        context: AuthenticatedContext,
        token_service: AuthorizationTokenService,
        adapter_registry: AdapterRegistry,
    ) -> None:
        self._session = session
        self._context = context
        self._token_service = token_service
        self._adapter_registry = adapter_registry
        self._exec_repo = TenantScopedRepository(
            session=session, model=ExecutionRecord, context=context
        )
        self._audit = AuditLedgerService(session=session, context=context)

    @staticmethod
    def _compute_request_hash(
        *,
        actor_id: str,
        action_type: str,
        vendor_id: UUID | None,
        resource_type: str,
        resource_id: str,
        payload: dict[str, Any],
        context_data: dict[str, Any],
    ) -> str:
        return compute_canonical_sha256(
            {
                "actor_id": actor_id,
                "action_type": action_type,
                "vendor_id": str(vendor_id) if vendor_id is not None else None,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "payload": payload,
                "context_data": context_data,
            }
        )

    def _get_by_idempotency_key(self, idempotency_key: str) -> ExecutionRecord | None:
        return self._session.execute(
            select(ExecutionRecord).where(
                ExecutionRecord.tenant_id == self._context.tenant_id,
                ExecutionRecord.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()

    def _append_event(
        self,
        *,
        execution_id: UUID,
        event_type: str,
        actor_id: str,
        details: dict[str, Any],
        occurred_at: datetime,
    ) -> None:
        self._session.add(
            ExecutionEvent(
                tenant_id=self._context.tenant_id,
                execution_id=execution_id,
                event_type=event_type,
                actor_id=actor_id,
                details_json=details,
                occurred_at=occurred_at,
            )
        )

    def _run_readback_verification(
        self,
        *,
        record: ExecutionRecord,
        adapter: ExecutionAdapter,
        payload: dict[str, Any],
        context_data: dict[str, Any],
    ) -> VerificationRecord:
        now = datetime.now(UTC)
        ctx = AdapterInvocationContext(
            execution_id=record.id,
            tenant_id=record.tenant_id,
            vendor_id=record.vendor_id,
            action_type=record.action_type,
            resource_type=record.resource_type,
            resource_id=record.resource_id,
            payload=payload,
            context_data=context_data,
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
            "verification_method": "ADAPTER_READ_BACK",
            "observed_outcome": verif_status,
        }
        verif_record = VerificationRecord(
            tenant_id=self._context.tenant_id,
            execution_id=record.id,
            adapter_name=adapter.adapter_name,
            verification_method="ADAPTER_READ_BACK",
            verification_status=verif_status,
            readback_json=readback_data,
            evidence_json=evidence,
            mismatch_details=mismatch_details,
            verified_by_actor_id=record.actor_id,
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
        self._append_event(
            execution_id=record.id,
            event_type=event_type,
            actor_id=record.actor_id,
            details={
                "verification_status": verif_status,
                "mismatch_details": mismatch_details,
            },
            occurred_at=now,
        )
        self._audit.append_event(
            actor_id=record.actor_id,
            event_type="VERIFICATION_RECORDED",
            entity_type="VERIFICATION",
            entity_id=str(record.id),
            payload={
                "execution_id": str(record.id),
                "execution_status": record.status,
                "verification_status": verif_status,
                "verification_method": "ADAPTER_READ_BACK",
                "evidence": evidence,
                "mismatch_details": mismatch_details,
            },
            occurred_at=now,
        )
        self._session.commit()
        self._session.refresh(record)
        self._session.refresh(verif_record)
        return verif_record

    def execute_action(
        self,
        *,
        signed_token: str,
        idempotency_key: str,
        actor_id: str,
        action_type: str,
        vendor_id: UUID | None,
        resource_type: str,
        resource_id: str,
        payload: dict[str, Any],
        context_data: dict[str, Any],
    ) -> tuple[ExecutionRecord, bool]:
        """Authorize, atomically redeem token, execute adapter, and record outcome.

        Returns ``(record, created)`` where ``created`` is False for idempotent replays.
        """
        clean_key = idempotency_key.strip()
        if not clean_key or len(clean_key) > 128:
            raise ExecutionGatewayError(
                "Idempotency-Key header must be a non-empty string up to 128 characters.",
                status_code=422,
                code="INVALID_IDEMPOTENCY_KEY",
            )

        request_hash = self._compute_request_hash(
            actor_id=actor_id,
            action_type=action_type,
            vendor_id=vendor_id,
            resource_type=resource_type,
            resource_id=resource_id,
            payload=payload,
            context_data=context_data,
        )

        existing = self._get_by_idempotency_key(clean_key)
        if existing is not None:
            if existing.request_hash != request_hash:
                raise ExecutionGatewayError(
                    "Idempotency-Key already used for a different execution request payload.",
                    status_code=409,
                    code="IDEMPOTENCY_KEY_CONFLICT",
                )
            return existing, False

        adapter = self._adapter_registry.resolve(action_type)
        if adapter is None:
            raise ExecutionGatewayError(
                f"No execution adapter registered for action_type '{action_type}'.",
                status_code=422,
                code="UNSUPPORTED_ACTION_TYPE",
            )

        try:
            redeemed_token = self._token_service.redeem_token(
                signed_token=signed_token,
                expected_actor_id=actor_id,
                expected_action_type=action_type,
                expected_vendor_id=vendor_id,
                expected_resource_type=resource_type,
                expected_resource_id=resource_id,
                expected_payload=payload,
                expected_context_data=context_data,
            )
        except AuthorizationTokenError as exc:
            if exc.code == "TOKEN_REPLAY_DETECTED":
                concurrent_existing = self._get_by_idempotency_key(clean_key)
                if concurrent_existing is not None:
                    if concurrent_existing.request_hash != request_hash:
                        raise ExecutionGatewayError(
                            "Idempotency-Key already used for a different execution request.",
                            status_code=409,
                            code="IDEMPOTENCY_KEY_CONFLICT",
                        ) from exc
                    return concurrent_existing, False
            raise ExecutionGatewayError(
                exc.message, status_code=exc.status_code, code=exc.code
            ) from exc

        now = datetime.now(UTC)
        record = ExecutionRecord(
            tenant_id=self._context.tenant_id,
            authorization_id=redeemed_token.id,
            decision_id=redeemed_token.decision_id,
            approval_id=redeemed_token.approval_id,
            vendor_id=redeemed_token.vendor_id,
            idempotency_key=clean_key,
            actor_id=actor_id,
            action_type=action_type,
            resource_type=resource_type,
            resource_id=resource_id,
            payload_hash=redeemed_token.payload_hash,
            context_hash=redeemed_token.context_hash,
            request_hash=request_hash,
            adapter_name=adapter.adapter_name,
            status="RUNNING",
            verification_status="PENDING",
            result_metadata_json={},
            started_at=now,
        )
        try:
            self._exec_repo.add(record)
            self._session.flush()
            self._append_event(
                execution_id=record.id,
                event_type="CREATED",
                actor_id=actor_id,
                details={
                    "authorization_id": str(redeemed_token.id),
                    "adapter_name": adapter.adapter_name,
                },
                occurred_at=now,
            )
            self._append_event(
                execution_id=record.id,
                event_type="RUNNING",
                actor_id=actor_id,
                details={"adapter_name": adapter.adapter_name},
                occurred_at=now + timedelta(microseconds=1),
            )
            self._audit.append_event(
                actor_id=actor_id,
                event_type="EXECUTION_STARTED",
                entity_type="EXECUTION",
                entity_id=str(record.id),
                payload={
                    "execution_id": str(record.id),
                    "authorization_id": str(redeemed_token.id),
                    "decision_id": str(redeemed_token.decision_id),
                    "action_type": action_type,
                    "resource_type": resource_type,
                    "resource_id": resource_id,
                    "payload_hash": redeemed_token.payload_hash,
                    "adapter_name": adapter.adapter_name,
                },
                occurred_at=now,
            )
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            concurrent = self._get_by_idempotency_key(clean_key)
            if concurrent is not None and concurrent.request_hash == request_hash:
                return concurrent, False
            raise ExecutionGatewayError(
                "Duplicate execution attempt blocked by idempotency/token constraint.",
                status_code=409,
                code="EXECUTION_CONFLICT",
            ) from exc

        ctx = AdapterInvocationContext(
            execution_id=record.id,
            tenant_id=record.tenant_id,
            vendor_id=record.vendor_id,
            action_type=record.action_type,
            resource_type=record.resource_type,
            resource_id=record.resource_id,
            payload=payload,
            context_data=context_data,
            idempotency_key=clean_key,
        )

        done_at = datetime.now(UTC)
        try:
            res = adapter.execute(ctx)
            record.status = "SUCCEEDED"
            record.external_reference = res.external_reference
            record.result_metadata_json = dict(res.metadata)
            record.completed_at = done_at
            self._append_event(
                execution_id=record.id,
                event_type="SUCCEEDED",
                actor_id=actor_id,
                details={
                    "external_reference": res.external_reference,
                    "adapter_name": adapter.adapter_name,
                },
                occurred_at=done_at,
            )
            self._audit.append_event(
                actor_id=actor_id,
                event_type="EXECUTION_SUCCEEDED",
                entity_type="EXECUTION",
                entity_id=str(record.id),
                payload={
                    "execution_id": str(record.id),
                    "external_reference": res.external_reference,
                    "adapter_name": adapter.adapter_name,
                    "verification_status": record.verification_status,
                },
                occurred_at=done_at,
            )
            self._session.commit()
        except AdapterExecutionFailureError as exc:
            record.status = "FAILED"
            record.verification_status = "UNVERIFIED"
            record.error_code = exc.code
            record.error_message = exc.message
            record.completed_at = done_at
            self._append_event(
                execution_id=record.id,
                event_type="FAILED",
                actor_id=actor_id,
                details={"error_code": exc.code, "error_message": exc.message},
                occurred_at=done_at,
            )
            self._audit.append_event(
                actor_id=actor_id,
                event_type="EXECUTION_FAILED",
                entity_type="EXECUTION",
                entity_id=str(record.id),
                payload={
                    "execution_id": str(record.id),
                    "error_code": exc.code,
                    "error_message": exc.message,
                },
                occurred_at=done_at,
            )
            self._session.commit()
            self._session.refresh(record)
            return record, True
        except (AdapterUncertainOutcomeError, Exception) as exc:
            error_code = (
                exc.code
                if isinstance(exc, AdapterUncertainOutcomeError)
                else "ADAPTER_UNCERTAIN_EXCEPTION"
            )
            error_msg = exc.message if isinstance(exc, AdapterUncertainOutcomeError) else str(exc)
            record.status = "UNKNOWN"
            record.verification_status = "PENDING"
            record.error_code = error_code
            record.error_message = error_msg
            record.completed_at = done_at
            self._append_event(
                execution_id=record.id,
                event_type="UNKNOWN",
                actor_id=actor_id,
                details={
                    "error_code": error_code,
                    "error_message": error_msg,
                    "reconciliation_required": True,
                },
                occurred_at=done_at,
            )
            self._audit.append_event(
                actor_id=actor_id,
                event_type="EXECUTION_UNKNOWN",
                entity_type="EXECUTION",
                entity_id=str(record.id),
                payload={
                    "execution_id": str(record.id),
                    "error_code": error_code,
                    "error_message": error_msg,
                    "reconciliation_required": True,
                },
                occurred_at=done_at,
            )
            self._session.commit()
            self._session.refresh(record)
            return record, True

        if adapter.supports_verification:
            self._run_readback_verification(
                record=record,
                adapter=adapter,
                payload=payload,
                context_data=context_data,
            )
        else:
            record.verification_status = "UNVERIFIED"
            self._session.commit()
            self._session.refresh(record)

        return record, True

    def get_execution(self, execution_id: UUID) -> tuple[ExecutionRecord, list[ExecutionEvent]]:
        record = self._exec_repo.get_by_id(execution_id)
        if record is None:
            raise ExecutionGatewayError(
                f"ExecutionRecord '{execution_id}' not found",
                status_code=404,
                code="EXECUTION_NOT_FOUND",
            )
        events = list(
            self._session.execute(
                select(ExecutionEvent)
                .where(
                    ExecutionEvent.tenant_id == self._context.tenant_id,
                    ExecutionEvent.execution_id == execution_id,
                )
                .order_by(ExecutionEvent.occurred_at.asc(), ExecutionEvent.id.asc())
            )
            .scalars()
            .all()
        )
        return record, events

    def list_executions(
        self, *, limit: int = 50, offset: int = 0
    ) -> tuple[list[ExecutionRecord], int]:
        items = self._exec_repo.list_all(limit=limit, offset=offset)
        total = self._session.execute(
            select(func.count())
            .select_from(ExecutionRecord)
            .where(ExecutionRecord.tenant_id == self._context.tenant_id)
        ).scalar_one()
        return items, int(total)

    def get_verification_history(
        self, execution_id: UUID
    ) -> tuple[ExecutionRecord, list[VerificationRecord]]:
        record = self._exec_repo.get_by_id(execution_id)
        if record is None:
            raise ExecutionGatewayError(
                f"ExecutionRecord '{execution_id}' not found",
                status_code=404,
                code="EXECUTION_NOT_FOUND",
            )
        verifications = list(
            self._session.execute(
                select(VerificationRecord)
                .where(
                    VerificationRecord.tenant_id == self._context.tenant_id,
                    VerificationRecord.execution_id == execution_id,
                )
                .order_by(VerificationRecord.verified_at.desc(), VerificationRecord.id.desc())
            )
            .scalars()
            .all()
        )
        return record, verifications

    def trigger_verification(
        self,
        *,
        execution_id: UUID,
        expected_payload: dict[str, Any] | None = None,
    ) -> VerificationRecord:
        record = self._exec_repo.get_by_id(execution_id)
        if record is None:
            raise ExecutionGatewayError(
                f"ExecutionRecord '{execution_id}' not found",
                status_code=404,
                code="EXECUTION_NOT_FOUND",
            )
        adapter = self._adapter_registry.resolve(record.action_type)
        if adapter is None or not adapter.supports_verification:
            raise ExecutionGatewayError(
                f"Adapter for '{record.action_type}' does not support read-back verification.",
                status_code=422,
                code="VERIFICATION_UNSUPPORTED",
            )
        payload_to_check = expected_payload if expected_payload is not None else {}
        if compute_canonical_sha256(payload_to_check) != record.payload_hash:
            if expected_payload is None:
                raise ExecutionGatewayError(
                    "expected_payload is required for read-back verification.",
                    status_code=422,
                    code="EXPECTED_PAYLOAD_REQUIRED",
                )
            raise ExecutionGatewayError(
                "Provided expected_payload does not match execution payload_hash.",
                status_code=422,
                code="PAYLOAD_HASH_MISMATCH",
            )
        return self._run_readback_verification(
            record=record,
            adapter=adapter,
            payload=payload_to_check,
            context_data={},
        )
