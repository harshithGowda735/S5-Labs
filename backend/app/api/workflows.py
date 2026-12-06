"""LangGraph Workflow Orchestration API endpoints (Phase 10)."""

from __future__ import annotations

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.database.models.workflow import AgentTaskRecord, WorkflowRecord
from app.database.session import get_db_session
from app.modules.orchestration.schemas import (
    AgentTaskResponse,
    AgentTaskStatus,
    WorkflowDetailResponse,
    WorkflowListResponse,
    WorkflowResponse,
    WorkflowStartRequest,
    WorkflowStatus,
)
from app.modules.orchestration.service import (
    OrchestrationError,
    WorkflowOrchestrationService,
)

workflows_router = APIRouter(prefix="/workflows", tags=["LangGraph Orchestration"])


def _to_wf_response(wf: WorkflowRecord) -> WorkflowResponse:
    return WorkflowResponse(
        id=wf.id,
        tenant_id=wf.tenant_id,
        vendor_id=wf.vendor_id,
        workflow_type=wf.workflow_type,
        status=cast(WorkflowStatus, wf.status),
        current_node=wf.current_node,
        idempotency_key=wf.idempotency_key,
        correlation_id=wf.correlation_id,
        state_json=wf.state_json,
        proposed_actions_json=wf.proposed_actions_json,
        policy_decision_id=wf.policy_decision_id,
        approval_id=wf.approval_id,
        error_code=wf.error_code,
        error_message=wf.error_message,
        started_at=wf.started_at,
        completed_at=wf.completed_at,
        created_at=wf.created_at,
        updated_at=wf.updated_at,
    )


def _to_task_response(task: AgentTaskRecord) -> AgentTaskResponse:
    return AgentTaskResponse(
        id=task.id,
        tenant_id=task.tenant_id,
        workflow_id=task.workflow_id,
        agent_id=task.agent_id,
        status=cast(AgentTaskStatus, task.status),
        result_json=task.result_json,
        evidence_references_json=task.evidence_references_json,
        warnings_json=task.warnings_json,
        proposed_actions_json=task.proposed_actions_json,
        confidence=task.confidence,
        attempt_number=task.attempt_number,
        executed_at=task.executed_at,
    )


@workflows_router.post(
    "",
    response_model=WorkflowResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start a bounded LangGraph analytical/governance workflow",
)
def start_workflow(
    payload: WorkflowStartRequest,
    response: Response,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> WorkflowResponse:
    service = WorkflowOrchestrationService(session=session, context=context)
    try:
        wf, created = service.start_workflow(
            workflow_type=payload.workflow_type,
            vendor_id=payload.vendor_id,
            input_parameters=payload.input_parameters,
            idempotency_key=idempotency_key,
            max_retries=payload.max_retries,
        )
    except OrchestrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if not created:
        response.status_code = status.HTTP_200_OK
    return _to_wf_response(wf)


@workflows_router.get(
    "",
    response_model=WorkflowListResponse,
    status_code=status.HTTP_200_OK,
    summary="List tenant-scoped workflows",
)
def list_workflows(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> WorkflowListResponse:
    service = WorkflowOrchestrationService(session=session, context=context)
    items, total = service.list_workflows(limit=limit, offset=offset)
    return WorkflowListResponse(
        items=[_to_wf_response(wf) for wf in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@workflows_router.get(
    "/{workflow_id}",
    response_model=WorkflowDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve workflow state, agent tasks, and checkpoint count",
)
def get_workflow(
    workflow_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkflowDetailResponse:
    service = WorkflowOrchestrationService(session=session, context=context)
    try:
        wf, tasks, cp_count = service.get_workflow(workflow_id)
    except OrchestrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return WorkflowDetailResponse(
        workflow=_to_wf_response(wf),
        agent_tasks=[_to_task_response(t) for t in tasks],
        checkpoint_count=cp_count,
    )


@workflows_router.post(
    "/{workflow_id}/resume",
    response_model=WorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Resume a checkpointed workflow",
)
def resume_workflow(
    workflow_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkflowResponse:
    service = WorkflowOrchestrationService(session=session, context=context)
    try:
        wf = service.resume_workflow(workflow_id)
    except OrchestrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_wf_response(wf)


@workflows_router.post(
    "/{workflow_id}/cancel",
    response_model=WorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel a non-terminal workflow",
)
def cancel_workflow(
    workflow_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkflowResponse:
    service = WorkflowOrchestrationService(session=session, context=context)
    try:
        wf = service.cancel_workflow(workflow_id)
    except OrchestrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_wf_response(wf)
