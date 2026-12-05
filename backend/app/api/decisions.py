"""Deterministic Policy Decision Engine API endpoints."""

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.database.models.policy import PolicyDecision
from app.database.session import get_db_session
from app.modules.policy_engine.decision_service import (
    DecisionServiceError,
    PolicyDecisionService,
)
from app.modules.policy_engine.schemas import (
    ActionType,
    PolicyDecisionListResponse,
    PolicyDecisionRequest,
    PolicyDecisionResponse,
    PolicyOutcome,
)

decisions_router = APIRouter(prefix="/policies", tags=["Policy Decisions"])


def _to_decision_response(dec: PolicyDecision) -> PolicyDecisionResponse:
    return PolicyDecisionResponse(
        id=dec.id,
        tenant_id=dec.tenant_id,
        vendor_id=dec.vendor_id,
        actor_id=dec.actor_id,
        actor_type=dec.actor_type,
        action_type=dec.action_type,
        resource_type=dec.resource_type,
        resource_id=dec.resource_id,
        input_digest=dec.input_digest,
        outcome=cast(PolicyOutcome, dec.outcome),
        reason_codes=list(dec.reason_codes),
        evaluated_policies=list(dec.evaluated_policies_json),
        matched_conditions=list(dec.matched_conditions_json),
        evidence_references=list(dec.evidence_references_json),
        evaluated_at=dec.evaluated_at,
        created_at=dec.created_at,
    )


@decisions_router.post(
    "/evaluate",
    response_model=PolicyDecisionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Evaluate a proposed action against active, approved tenant policies",
)
def evaluate_policy_decision(
    payload: PolicyDecisionRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PolicyDecisionResponse:
    service = PolicyDecisionService(session=session, context=context)
    try:
        decision = service.evaluate_action(
            actor_id=payload.actor_id,
            actor_type=payload.actor_type,
            action_type=payload.action_type,
            vendor_id=payload.vendor_id,
            resource_type=payload.resource_type,
            resource_id=payload.resource_id,
            proposed_parameters=payload.proposed_parameters,
            context_data=payload.context_data,
            evaluation_date=payload.evaluation_date,
        )
    except DecisionServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_decision_response(decision)


@decisions_router.get(
    "/decisions",
    response_model=PolicyDecisionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List immutable policy decisions for the authenticated tenant",
)
def list_policy_decisions(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    vendor_id: Annotated[UUID | None, Query()] = None,
    action_type: Annotated[ActionType | None, Query()] = None,
    outcome: Annotated[PolicyOutcome | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PolicyDecisionListResponse:
    service = PolicyDecisionService(session=session, context=context)
    rows, total = service.list_decisions(
        vendor_id=vendor_id,
        action_type=action_type,
        outcome=outcome,
        limit=limit,
        offset=offset,
    )
    return PolicyDecisionListResponse(
        total=total,
        decisions=[_to_decision_response(d) for d in rows],
    )


@decisions_router.get(
    "/decisions/{decision_id}",
    response_model=PolicyDecisionResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve an immutable policy decision record",
)
def get_policy_decision(
    decision_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PolicyDecisionResponse:
    service = PolicyDecisionService(session=session, context=context)
    try:
        decision = service.get_decision(decision_id)
    except DecisionServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_decision_response(decision)
