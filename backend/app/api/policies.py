"""Contract-to-Policy Compiler and versioned policy lifecycle API endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.database.models.policy import Policy, PolicyVersion
from app.database.session import get_db_session
from app.modules.policy_engine.schemas import (
    CompileObligationRequest,
    PolicyDecisionActionRequest,
    PolicyDetailResponse,
    PolicyListResponse,
    PolicyStatus,
    PolicySummaryResponse,
    PolicyType,
    PolicyVersionListResponse,
    PolicyVersionResponse,
)
from app.modules.policy_engine.service import PolicyService, PolicyServiceError

policies_router = APIRouter(prefix="/policies", tags=["Policies"])


def _to_version_response(ver: PolicyVersion) -> PolicyVersionResponse:
    return PolicyVersionResponse(
        id=ver.id,
        tenant_id=ver.tenant_id,
        policy_id=ver.policy_id,
        version_num=ver.version_num,
        source_obligation_id=ver.source_obligation_id,
        source_document_id=ver.source_document_id,
        source_page_number=ver.source_page_number,
        vendor_id=ver.vendor_id,
        policy_type=ver.policy_type,
        status=ver.status,
        parameters_json=dict(ver.parameters_json),
        effective_from=ver.effective_from,
        effective_until=ver.effective_until,
        compilation_metadata=dict(ver.compilation_metadata),
        compiled_by_user_id=ver.compiled_by_user_id,
        compiled_at=ver.compiled_at,
        approved_by_user_id=ver.approved_by_user_id,
        approved_at=ver.approved_at,
        activated_by_user_id=ver.activated_by_user_id,
        activated_at=ver.activated_at,
        deactivated_by_user_id=ver.deactivated_by_user_id,
        deactivated_at=ver.deactivated_at,
        review_notes=ver.review_notes,
        created_at=ver.created_at,
    )


def _to_policy_summary(policy: Policy) -> PolicySummaryResponse:
    return PolicySummaryResponse(
        id=policy.id,
        tenant_id=policy.tenant_id,
        vendor_id=policy.vendor_id,
        policy_type=policy.policy_type,
        policy_key=policy.policy_key,
        status=policy.status,
        active_version_id=policy.active_version_id,
        latest_version_num=policy.latest_version_num,
        created_at=policy.created_at,
        updated_at=policy.updated_at,
    )


@policies_router.post(
    "/compile/{obligation_id}",
    response_model=PolicyVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Compile a VALIDATED contractual obligation into a versioned policy",
)
def compile_obligation(
    obligation_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    payload: Annotated[CompileObligationRequest | None, Body()] = None,
) -> PolicyVersionResponse:
    service = PolicyService(session=session, context=context)
    try:
        version = service.compile_obligation(
            obligation_id,
            effective_from=payload.effective_from if payload else None,
            effective_until=payload.effective_until if payload else None,
        )
    except PolicyServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_version_response(version)


@policies_router.get(
    "",
    response_model=PolicyListResponse,
    status_code=status.HTTP_200_OK,
    summary="List tenant-owned policies",
)
def list_policies(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    vendor_id: Annotated[UUID | None, Query()] = None,
    policy_type: Annotated[PolicyType | None, Query()] = None,
    policy_status: Annotated[PolicyStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PolicyListResponse:
    service = PolicyService(session=session, context=context)
    rows, total = service.list_policies(
        vendor_id=vendor_id,
        policy_type=policy_type,
        status=policy_status,
        limit=limit,
        offset=offset,
    )
    return PolicyListResponse(total=total, policies=[_to_policy_summary(p) for p in rows])


@policies_router.get(
    "/{policy_id}",
    response_model=PolicyDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a tenant-owned policy and its version history",
)
def get_policy(
    policy_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PolicyDetailResponse:
    service = PolicyService(session=session, context=context)
    try:
        policy, versions = service.get_policy_with_versions(policy_id)
    except PolicyServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PolicyDetailResponse(
        policy=_to_policy_summary(policy),
        versions=[_to_version_response(v) for v in versions],
    )


@policies_router.get(
    "/{policy_id}/versions",
    response_model=PolicyVersionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List versions for a tenant-owned policy",
)
def list_policy_versions(
    policy_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PolicyVersionListResponse:
    service = PolicyService(session=session, context=context)
    try:
        policy, versions = service.get_policy_with_versions(policy_id)
    except PolicyServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PolicyVersionListResponse(
        policy_id=policy.id,
        total=len(versions),
        versions=[_to_version_response(v) for v in versions],
    )


@policies_router.post(
    "/{policy_id}/versions/{version_id}/approve",
    response_model=PolicyVersionResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve a compiled policy version",
)
def approve_policy_version(
    policy_id: UUID,
    version_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    payload: Annotated[PolicyDecisionActionRequest | None, Body()] = None,
) -> PolicyVersionResponse:
    service = PolicyService(session=session, context=context)
    try:
        version = service.approve_version(
            policy_id,
            version_id,
            review_notes=payload.review_notes if payload else None,
        )
    except PolicyServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_version_response(version)


@policies_router.post(
    "/{policy_id}/versions/{version_id}/activate",
    response_model=PolicyVersionResponse,
    status_code=status.HTTP_200_OK,
    summary="Activate an APPROVED policy version",
)
def activate_policy_version(
    policy_id: UUID,
    version_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    payload: Annotated[PolicyDecisionActionRequest | None, Body()] = None,
) -> PolicyVersionResponse:
    service = PolicyService(session=session, context=context)
    try:
        version = service.activate_version(
            policy_id,
            version_id,
            review_notes=payload.review_notes if payload else None,
        )
    except PolicyServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_version_response(version)


@policies_router.post(
    "/{policy_id}/versions/{version_id}/reject",
    response_model=PolicyVersionResponse,
    status_code=status.HTTP_200_OK,
    summary="Reject a compiled policy version",
)
def reject_policy_version(
    policy_id: UUID,
    version_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    payload: Annotated[PolicyDecisionActionRequest | None, Body()] = None,
) -> PolicyVersionResponse:
    service = PolicyService(session=session, context=context)
    try:
        version = service.reject_version(
            policy_id,
            version_id,
            review_notes=payload.review_notes if payload else None,
        )
    except PolicyServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_version_response(version)


@policies_router.post(
    "/{policy_id}/deactivate",
    response_model=PolicyDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Deactivate an ACTIVE policy",
)
def deactivate_policy(
    policy_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    payload: Annotated[PolicyDecisionActionRequest | None, Body()] = None,
) -> PolicyDetailResponse:
    service = PolicyService(session=session, context=context)
    try:
        policy, versions = service.deactivate_policy(
            policy_id,
            review_notes=payload.review_notes if payload else None,
        )
    except PolicyServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PolicyDetailResponse(
        policy=_to_policy_summary(policy),
        versions=[_to_version_response(v) for v in versions],
    )
