"""Secure Execution Gateway API endpoints (Phase 8)."""

from __future__ import annotations

from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.authorizations import get_key_management_provider
from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.core.config import Settings, get_settings
from app.database.models.execution import ExecutionEvent, ExecutionRecord, VerificationRecord
from app.database.session import get_db_session
from app.modules.authorization.keys import KeyManagementProvider
from app.modules.authorization.token_service import AuthorizationTokenService
from app.modules.execution_gateway.adapters import AdapterRegistry
from app.modules.execution_gateway.schemas import (
    ExecutionDetailResponse,
    ExecutionEventResponse,
    ExecutionListResponse,
    ExecutionRecordResponse,
    ExecutionRequest,
    ExecutionStatus,
    ExecutionVerificationResponse,
    VerificationRecordResponse,
    VerificationStatus,
)
from app.modules.execution_gateway.service import (
    ExecutionGatewayError,
    ExecutionGatewayService,
)
from app.modules.verification.service import (
    VerificationService,
    VerificationServiceError,
)

executions_router = APIRouter(prefix="/executions", tags=["Execution Gateway"])

_DEFAULT_ADAPTER_REGISTRY = AdapterRegistry()


def _get_app_settings(request: Request) -> Settings:
    state_settings: Settings | None = getattr(request.app.state, "settings", None)
    return state_settings if state_settings is not None else get_settings()


def get_adapter_registry() -> AdapterRegistry:
    """Resolve the controlled execution adapter registry (overridable in tests)."""
    return _DEFAULT_ADAPTER_REGISTRY


def _to_exec_response(rec: ExecutionRecord) -> ExecutionRecordResponse:
    return ExecutionRecordResponse(
        id=rec.id,
        tenant_id=rec.tenant_id,
        authorization_id=rec.authorization_id,
        decision_id=rec.decision_id,
        approval_id=rec.approval_id,
        vendor_id=rec.vendor_id,
        idempotency_key=rec.idempotency_key,
        actor_id=rec.actor_id,
        action_type=rec.action_type,
        resource_type=rec.resource_type,
        resource_id=rec.resource_id,
        payload_hash=rec.payload_hash,
        context_hash=rec.context_hash,
        request_hash=rec.request_hash,
        adapter_name=rec.adapter_name,
        external_reference=rec.external_reference,
        status=cast(ExecutionStatus, rec.status),
        verification_status=cast(VerificationStatus, rec.verification_status),
        result_metadata_json=rec.result_metadata_json,
        error_code=rec.error_code,
        error_message=rec.error_message,
        started_at=rec.started_at,
        completed_at=rec.completed_at,
        created_at=rec.created_at,
        updated_at=rec.updated_at,
    )


def _to_event_response(ev: ExecutionEvent) -> ExecutionEventResponse:
    return ExecutionEventResponse(
        id=ev.id,
        tenant_id=ev.tenant_id,
        execution_id=ev.execution_id,
        event_type=ev.event_type,
        actor_id=ev.actor_id,
        details_json=ev.details_json,
        occurred_at=ev.occurred_at,
    )


def _to_verif_response(rec: VerificationRecord) -> VerificationRecordResponse:
    return VerificationRecordResponse(
        id=rec.id,
        tenant_id=rec.tenant_id,
        execution_id=rec.execution_id,
        adapter_name=rec.adapter_name,
        verification_method=rec.verification_method,
        verification_status=cast(VerificationStatus, rec.verification_status),
        readback_json=rec.readback_json,
        evidence_json=rec.evidence_json,
        mismatch_details=rec.mismatch_details,
        verified_by_actor_id=rec.verified_by_actor_id,
        verified_at=rec.verified_at,
    )


def _build_gateway_service(
    *,
    context: AuthenticatedContext,
    session: Session,
    key_provider: KeyManagementProvider,
    settings: Settings,
    adapter_registry: AdapterRegistry,
) -> ExecutionGatewayService:
    token_service = AuthorizationTokenService(
        session=session,
        context=context,
        key_provider=key_provider,
        default_ttl_seconds=settings.S5_AUTHZ_TOKEN_TTL_SECONDS,
    )
    return ExecutionGatewayService(
        session=session,
        context=context,
        token_service=token_service,
        adapter_registry=adapter_registry,
    )


@executions_router.post(
    "",
    response_model=ExecutionRecordResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Execute an authorized action through the Secure Execution Gateway",
)
def execute_authorized_action(
    payload: ExecutionRequest,
    response: Response,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    key_provider: Annotated[KeyManagementProvider, Depends(get_key_management_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    adapter_registry: Annotated[AdapterRegistry, Depends(get_adapter_registry)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ExecutionRecordResponse:
    if not idempotency_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Missing required Idempotency-Key header.",
        )

    service = _build_gateway_service(
        context=context,
        session=session,
        key_provider=key_provider,
        settings=settings,
        adapter_registry=adapter_registry,
    )
    try:
        record, created = service.execute_action(
            signed_token=payload.signed_token,
            idempotency_key=idempotency_key,
            actor_id=payload.actor_id,
            action_type=payload.action_type,
            vendor_id=payload.vendor_id,
            resource_type=payload.resource_type,
            resource_id=payload.resource_id,
            payload=payload.payload,
            context_data=payload.context_data,
        )
    except ExecutionGatewayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    if not created:
        response.status_code = status.HTTP_200_OK
    return _to_exec_response(record)


@executions_router.get(
    "",
    response_model=ExecutionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List tenant-scoped execution records",
)
def list_executions(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    key_provider: Annotated[KeyManagementProvider, Depends(get_key_management_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    adapter_registry: Annotated[AdapterRegistry, Depends(get_adapter_registry)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExecutionListResponse:
    service = _build_gateway_service(
        context=context,
        session=session,
        key_provider=key_provider,
        settings=settings,
        adapter_registry=adapter_registry,
    )
    items, total = service.list_executions(limit=limit, offset=offset)
    return ExecutionListResponse(
        items=[_to_exec_response(rec) for rec in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@executions_router.get(
    "/{execution_id}",
    response_model=ExecutionDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve an execution record and its immutable event history",
)
def get_execution(
    execution_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    key_provider: Annotated[KeyManagementProvider, Depends(get_key_management_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    adapter_registry: Annotated[AdapterRegistry, Depends(get_adapter_registry)],
) -> ExecutionDetailResponse:
    service = _build_gateway_service(
        context=context,
        session=session,
        key_provider=key_provider,
        settings=settings,
        adapter_registry=adapter_registry,
    )
    try:
        record, events = service.get_execution(execution_id)
    except ExecutionGatewayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ExecutionDetailResponse(
        execution=_to_exec_response(record),
        events=[_to_event_response(ev) for ev in events],
    )


@executions_router.get(
    "/{execution_id}/verification",
    response_model=ExecutionVerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve read-back verification status and history for an execution",
)
def get_execution_verification(
    execution_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    key_provider: Annotated[KeyManagementProvider, Depends(get_key_management_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    adapter_registry: Annotated[AdapterRegistry, Depends(get_adapter_registry)],
) -> ExecutionVerificationResponse:
    service = _build_gateway_service(
        context=context,
        session=session,
        key_provider=key_provider,
        settings=settings,
        adapter_registry=adapter_registry,
    )
    try:
        record, verifications = service.get_verification_history(execution_id)
    except ExecutionGatewayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ExecutionVerificationResponse(
        execution_id=record.id,
        execution_status=cast(ExecutionStatus, record.status),
        verification_status=cast(VerificationStatus, record.verification_status),
        records=[_to_verif_response(v) for v in verifications],
    )


@executions_router.post(
    "/{execution_id}/verify",
    response_model=VerificationRecordResponse,
    status_code=status.HTTP_200_OK,
    summary="Trigger independent read-back verification for an execution record",
)
def verify_execution_readback(
    execution_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    adapter_registry: Annotated[AdapterRegistry, Depends(get_adapter_registry)],
    expected_payload: dict[str, Any] | None = None,
) -> VerificationRecordResponse:
    verif_service = VerificationService(
        session=session,
        context=context,
        adapter_registry=adapter_registry,
    )
    try:
        verif = verif_service.verify_execution(
            execution_id=execution_id,
            expected_payload=expected_payload,
        )
    except VerificationServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_verif_response(verif)


@executions_router.post(
    "/{execution_id}/reconcile",
    response_model=VerificationRecordResponse,
    status_code=status.HTTP_200_OK,
    summary="Reconcile an UNKNOWN execution outcome via read-back without re-executing",
)
def reconcile_unknown_execution(
    execution_id: UUID,
    expected_payload: dict[str, Any],
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    adapter_registry: Annotated[AdapterRegistry, Depends(get_adapter_registry)],
) -> VerificationRecordResponse:
    verif_service = VerificationService(
        session=session,
        context=context,
        adapter_registry=adapter_registry,
    )
    try:
        verif = verif_service.reconcile_unknown_execution(
            execution_id=execution_id,
            expected_payload=expected_payload,
        )
    except VerificationServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_verif_response(verif)
