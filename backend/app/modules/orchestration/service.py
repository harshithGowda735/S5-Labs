"""Phase 10: LangGraph Workflow Orchestration Service."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from langchain_core.runnables import RunnableConfig
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.approval import ApprovalRequest
from app.database.models.vendor import Vendor
from app.database.models.workflow import (
    AgentTaskRecord,
    WorkflowCheckpointRecord,
    WorkflowRecord,
)
from app.database.tenant_scope import TenantScopedRepository
from app.modules.audit.service import AuditLedgerService
from app.modules.orchestration.agents import sanitize_workflow_payload
from app.modules.orchestration.checkpointer import PostgresWorkflowCheckpointSaver
from app.modules.orchestration.graph import AnalyticalAgent, build_workflow_graph
from app.modules.orchestration.schemas import WorkflowState, WorkflowType


class OrchestrationError(Exception):
    """Typed domain error for LangGraph workflow orchestration."""

    def __init__(
        self, message: str, *, status_code: int, code: str = "ORCHESTRATION_ERROR"
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class WorkflowOrchestrationService:
    """Manages tenant-scoped LangGraph workflow execution, checkpointing, and inspection."""

    def __init__(self, *, session: Session, context: AuthenticatedContext) -> None:
        self._session = session
        self._context = context
        self._wf_repo = TenantScopedRepository(
            session=session, model=WorkflowRecord, context=context
        )
        self._audit = AuditLedgerService(session=session, context=context)

    def _apply_final_state(
        self,
        *,
        wf: WorkflowRecord,
        final_state: dict[str, Any],
        now: datetime,
    ) -> None:
        sanitized_state = sanitize_workflow_payload(final_state)
        wf.status = str(sanitized_state.get("status", "COMPLETED"))
        wf.current_node = str(sanitized_state.get("current_node", "end"))
        wf.state_json = sanitized_state
        wf.proposed_actions_json = list(sanitized_state.get("proposed_actions", []))
        policy_dec = sanitized_state.get("policy_decision")
        if isinstance(policy_dec, dict) and policy_dec.get("id"):
            wf.policy_decision_id = UUID(str(policy_dec["id"]))
        app_req = sanitized_state.get("approval_request")
        if isinstance(app_req, dict) and app_req.get("id"):
            wf.approval_id = UUID(str(app_req["id"]))
        wf.error_code = sanitized_state.get("error_code")
        wf.error_message = sanitized_state.get("error_message")
        if wf.status in {"COMPLETED", "FAILED", "INSUFFICIENT_EVIDENCE", "NEEDS_REVIEW"}:
            wf.completed_at = now

    def start_workflow(
        self,
        *,
        workflow_type: WorkflowType,
        vendor_id: UUID | None,
        input_parameters: dict[str, Any],
        idempotency_key: str | None = None,
        max_retries: int = 1,
        agent_overrides: dict[str, AnalyticalAgent] | None = None,
    ) -> tuple[WorkflowRecord, bool]:
        """Start (or idempotently return) a LangGraph workflow run."""
        clean_key = (idempotency_key or str(uuid4())).strip()
        if not clean_key or len(clean_key) > 128:
            raise OrchestrationError(
                "Idempotency-Key must be 1..128 characters.",
                status_code=422,
                code="INVALID_IDEMPOTENCY_KEY",
            )

        existing = self._session.execute(
            select(WorkflowRecord).where(
                WorkflowRecord.tenant_id == self._context.tenant_id,
                WorkflowRecord.idempotency_key == clean_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing, False

        if vendor_id is not None:
            vendor = self._session.execute(
                select(Vendor).where(
                    Vendor.id == vendor_id, Vendor.tenant_id == self._context.tenant_id
                )
            ).scalar_one_or_none()
            if vendor is None:
                raise OrchestrationError(
                    f"Vendor '{vendor_id}' not found in tenant.",
                    status_code=404,
                    code="VENDOR_NOT_FOUND",
                )

        now = datetime.now(UTC)
        correlation_id = f"wf-{uuid4()}"
        sanitized_inputs = sanitize_workflow_payload(input_parameters)

        wf = WorkflowRecord(
            tenant_id=self._context.tenant_id,
            vendor_id=vendor_id,
            workflow_type=workflow_type,
            status="RUNNING",
            current_node="start",
            idempotency_key=clean_key,
            correlation_id=correlation_id,
            input_json=sanitized_inputs,
            state_json={},
            proposed_actions_json=[],
            started_at=now,
        )
        try:
            self._wf_repo.add(wf)
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            concurrent_wf = self._session.execute(
                select(WorkflowRecord).where(
                    WorkflowRecord.tenant_id == self._context.tenant_id,
                    WorkflowRecord.idempotency_key == clean_key,
                )
            ).scalar_one_or_none()
            if concurrent_wf is not None:
                return concurrent_wf, False
            raise OrchestrationError(
                "Concurrent workflow creation conflict.",
                status_code=409,
                code="WORKFLOW_CONFLICT",
            ) from exc

        initial_state = WorkflowState(
            workflow_id=str(wf.id),
            tenant_id=str(self._context.tenant_id),
            vendor_id=str(vendor_id) if vendor_id else None,
            workflow_type=workflow_type,
            actor_user_id=str(self._context.user_id),
            correlation_id=correlation_id,
            input_parameters=sanitized_inputs,
            max_retries=max_retries,
        )

        checkpointer = PostgresWorkflowCheckpointSaver(
            bind=self._session.get_bind(),
            tenant_id=self._context.tenant_id,
            workflow_id=wf.id,
        )
        graph = build_workflow_graph(
            session=self._session,
            context=self._context,
            workflow_id=wf.id,
            checkpointer=checkpointer,
            agent_overrides=agent_overrides,
        )
        config: RunnableConfig = {"configurable": {"thread_id": str(wf.id)}}
        final_state: dict[str, Any] = graph.invoke(initial_state, config=config)

        done_at = datetime.now(UTC)
        self._apply_final_state(wf=wf, final_state=final_state, now=done_at)
        self._audit.append_event(
            actor_id=str(self._context.user_id),
            event_type="WORKFLOW_EXECUTED",
            entity_type="WORKFLOW",
            entity_id=str(wf.id),
            payload={
                "workflow_id": str(wf.id),
                "workflow_type": wf.workflow_type,
                "status": wf.status,
                "policy_decision_id": str(wf.policy_decision_id) if wf.policy_decision_id else None,
                "approval_id": str(wf.approval_id) if wf.approval_id else None,
            },
            occurred_at=done_at,
        )
        self._session.commit()
        self._session.refresh(wf)
        return wf, True

    def resume_workflow(
        self,
        workflow_id: UUID,
        *,
        agent_overrides: dict[str, AnalyticalAgent] | None = None,
    ) -> WorkflowRecord:
        """Resume a checkpointed workflow (e.g. after STEP_UP human approval or failure)."""
        wf = self._wf_repo.get_by_id(workflow_id)
        if wf is None:
            raise OrchestrationError(
                f"Workflow '{workflow_id}' not found",
                status_code=404,
                code="WORKFLOW_NOT_FOUND",
            )
        if wf.status in {"COMPLETED", "CANCELLED"}:
            raise OrchestrationError(
                f"Workflow in status '{wf.status}' cannot be resumed.",
                status_code=409,
                code="WORKFLOW_TERMINAL",
            )

        checkpointer = PostgresWorkflowCheckpointSaver(
            bind=self._session.get_bind(),
            tenant_id=self._context.tenant_id,
            workflow_id=wf.id,
        )
        config: RunnableConfig = {"configurable": {"thread_id": str(wf.id)}}
        cp_tuple = checkpointer.get_tuple(config)
        if cp_tuple is None:
            raise OrchestrationError(
                "No LangGraph checkpoint found for workflow.",
                status_code=409,
                code="CHECKPOINT_NOT_FOUND",
            )

        now = datetime.now(UTC)
        if wf.status == "AWAITING_APPROVAL" and wf.approval_id is not None:
            approval = self._session.execute(
                select(ApprovalRequest).where(
                    ApprovalRequest.id == wf.approval_id,
                    ApprovalRequest.tenant_id == self._context.tenant_id,
                )
            ).scalar_one_or_none()
            if approval is None:
                raise OrchestrationError(
                    "Linked approval request not found.",
                    status_code=409,
                    code="APPROVAL_NOT_FOUND",
                )
            if approval.status == "PENDING":
                raise OrchestrationError(
                    "Linked approval request is still PENDING human decision.",
                    status_code=409,
                    code="APPROVAL_PENDING",
                )
            wf.status = "COMPLETED" if approval.status == "APPROVED" else "NEEDS_REVIEW"
            wf.current_node = "resumed_after_approval"
            wf.completed_at = now
            state_copy = dict(wf.state_json)
            state_copy["status"] = wf.status
            state_copy["current_node"] = wf.current_node
            state_copy["approval_request"] = {
                "id": str(approval.id),
                "status": approval.status,
                "payload_hash": approval.payload_hash,
            }
            wf.state_json = state_copy
            self._session.commit()
            self._session.refresh(wf)
            return wf

        # Resume from persisted checkpoint state via LangGraph
        channel_values = dict(cp_tuple.checkpoint.get("channel_values", {}))
        channel_values["retry_count"] = 0
        channel_values["status"] = "RUNNING"
        resumed_state = WorkflowState.model_validate(channel_values)
        graph = build_workflow_graph(
            session=self._session,
            context=self._context,
            workflow_id=wf.id,
            checkpointer=checkpointer,
            agent_overrides=agent_overrides,
        )
        final_state: dict[str, Any] = graph.invoke(resumed_state, config=config)
        self._apply_final_state(wf=wf, final_state=final_state, now=now)
        self._session.commit()
        self._session.refresh(wf)
        return wf

    def cancel_workflow(self, workflow_id: UUID) -> WorkflowRecord:
        wf = self._wf_repo.get_by_id(workflow_id)
        if wf is None:
            raise OrchestrationError(
                f"Workflow '{workflow_id}' not found",
                status_code=404,
                code="WORKFLOW_NOT_FOUND",
            )
        if wf.status in {"COMPLETED", "CANCELLED"}:
            raise OrchestrationError(
                f"Workflow in status '{wf.status}' cannot be cancelled.",
                status_code=409,
                code="WORKFLOW_TERMINAL",
            )
        wf.status = "CANCELLED"
        wf.completed_at = datetime.now(UTC)
        self._session.commit()
        self._session.refresh(wf)
        return wf

    def get_workflow(self, workflow_id: UUID) -> tuple[WorkflowRecord, list[AgentTaskRecord], int]:
        wf = self._wf_repo.get_by_id(workflow_id)
        if wf is None:
            raise OrchestrationError(
                f"Workflow '{workflow_id}' not found",
                status_code=404,
                code="WORKFLOW_NOT_FOUND",
            )
        tasks = list(
            self._session.execute(
                select(AgentTaskRecord)
                .where(
                    AgentTaskRecord.tenant_id == self._context.tenant_id,
                    AgentTaskRecord.workflow_id == wf.id,
                )
                .order_by(AgentTaskRecord.executed_at.asc(), AgentTaskRecord.attempt_number.asc())
            )
            .scalars()
            .all()
        )
        cp_count = self._session.execute(
            select(func.count())
            .select_from(WorkflowCheckpointRecord)
            .where(
                WorkflowCheckpointRecord.tenant_id == self._context.tenant_id,
                WorkflowCheckpointRecord.workflow_id == wf.id,
            )
        ).scalar_one()
        return wf, tasks, int(cp_count)

    def list_workflows(
        self, *, limit: int = 50, offset: int = 0
    ) -> tuple[list[WorkflowRecord], int]:
        items = self._wf_repo.list_all(limit=limit, offset=offset)
        total = self._session.execute(
            select(func.count())
            .select_from(WorkflowRecord)
            .where(WorkflowRecord.tenant_id == self._context.tenant_id)
        ).scalar_one()
        return items, int(total)
