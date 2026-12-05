"""Human Approval Workflow API endpoints."""

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.database.models.approval import ApprovalEvent, ApprovalRequest
from app.database.session import get_db_session
from app.modules.authorization.schemas import (
    ApprovalApproveRequest,
    ApprovalCancelRequest,
    ApprovalCreateRequest,
    ApprovalDetailResponse,
    ApprovalEventResponse,
    ApprovalEventType,
    ApprovalListResponse,
    ApprovalRejectRequest,
    ApprovalResponse,
    ApprovalStatus,
)
from app.modules.authorization.service import ApprovalService, ApprovalServiceError

approvals_router = APIRouter(prefix="/approvals", tags=["Approvals"])


def _to_approval_response(app_req: ApprovalRequest) -> ApprovalResponse:
    return ApprovalResponse(
        id=app_req.id,
        tenant_id=app_req.tenant_id,
        decision_id=app_req.decision_id,
        vendor_id=app_req.vendor_id,
        requester_user_id=app_req.requester_user_id,
        actor_id=app_req.actor_id,
        action_type=app_req.action_type,
        resource_type=app_req.resource_type,
        resource_id=app_req.resource_id,
        payload_hash=app_req.payload_hash,
        proposed_action=dict(app_req.proposed_action_json),
        evaluated_policies=list(app_req.evaluated_policies_json),
        evidence_references=list(app_req.evidence_references_json),
        status=cast(ApprovalStatus, app_req.status),
        expires_at=app_req.expires_at,
        decided_by_user_id=app_req.decided_by_user_id,
        decided_at=app_req.decided_at,
        decision_comment=app_req.decision_comment,
        created_at=app_req.created_at,
    )


def _to_event_response(ev: ApprovalEvent) -> ApprovalEventResponse:
    return ApprovalEventResponse(
        id=ev.id,
        approval_id=ev.approval_id,
        decision_id=ev.decision_id,
        event_type=cast(ApprovalEventType, ev.event_type),
        actor_user_id=ev.actor_user_id,
        comment=ev.comment,
        payload_hash=ev.payload_hash,
        occurred_at=ev.occurred_at,
    )


def _to_detail_response(
    app_req: ApprovalRequest, events: list[ApprovalEvent]
) -> ApprovalDetailResponse:
    return ApprovalDetailResponse(
        approval=_to_approval_response(app_req),
        events=[_to_event_response(e) for e in events],
    )


@approvals_router.post(
    "",
    response_model=ApprovalDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a human approval request from an eligible STEP_UP policy decision",
)
def create_approval(
    payload: ApprovalCreateRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ApprovalDetailResponse:
    service = ApprovalService(session=session, context=context)
    try:
        app_req, events = service.create_approval_request(
            decision_id=payload.decision_id,
            expires_in_seconds=payload.expires_in_seconds,
            comment=payload.comment,
        )
    except ApprovalServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_detail_response(app_req, events)


@approvals_router.get(
    "",
    response_model=ApprovalListResponse,
    status_code=status.HTTP_200_OK,
    summary="List tenant-owned approval requests",
)
def list_approvals(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    approval_status: Annotated[ApprovalStatus | None, Query(alias="status")] = None,
    decision_id: Annotated[UUID | None, Query()] = None,
    vendor_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApprovalListResponse:
    service = ApprovalService(session=session, context=context)
    rows, total = service.list_approvals(
        status=approval_status,
        decision_id=decision_id,
        vendor_id=vendor_id,
        limit=limit,
        offset=offset,
    )
    return ApprovalListResponse(
        total=total,
        approvals=[_to_approval_response(r) for r in rows],
    )


@approvals_router.get(
    "/{approval_id}",
    response_model=ApprovalDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve an approval request and its immutable event history",
)
def get_approval(
    approval_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ApprovalDetailResponse:
    service = ApprovalService(session=session, context=context)
    try:
        app_req, events = service.get_approval_with_events(approval_id)
    except ApprovalServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_detail_response(app_req, events)


@approvals_router.post(
    "/{approval_id}/approve",
    response_model=ApprovalDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve a PENDING request with payload_hash confirmation",
)
def approve_request(
    approval_id: UUID,
    payload: ApprovalApproveRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ApprovalDetailResponse:
    service = ApprovalService(session=session, context=context)
    try:
        app_req, events = service.approve_request(
            approval_id,
            payload_hash=payload.payload_hash,
            comment=payload.comment,
        )
    except ApprovalServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_detail_response(app_req, events)


@approvals_router.post(
    "/{approval_id}/reject",
    response_model=ApprovalDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Reject a PENDING approval request",
)
def reject_request(
    approval_id: UUID,
    payload: ApprovalRejectRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ApprovalDetailResponse:
    service = ApprovalService(session=session, context=context)
    try:
        app_req, events = service.reject_request(approval_id, comment=payload.comment)
    except ApprovalServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_detail_response(app_req, events)


@approvals_router.post(
    "/{approval_id}/cancel",
    response_model=ApprovalDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel a PENDING approval request",
)
def cancel_request(
    approval_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    payload: Annotated[ApprovalCancelRequest | None, Body()] = None,
) -> ApprovalDetailResponse:
    service = ApprovalService(session=session, context=context)
    try:
        app_req, events = service.cancel_request(
            approval_id,
            comment=payload.comment if payload else None,
        )
    except ApprovalServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_detail_response(app_req, events)
