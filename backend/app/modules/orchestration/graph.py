"""LangGraph StateGraph workflow definition with conditional routing and policy/approval gates."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol, cast
from uuid import UUID, uuid4

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.workflow import AgentTaskRecord
from app.modules.authorization.service import ApprovalService, ApprovalServiceError
from app.modules.orchestration.agents import (
    ContractAnalysisAgent,
    RenewalAnalysisAgent,
    SLAAnalysisAgent,
    SpendAnalysisAgent,
    UsageAnalysisAgent,
    sanitize_workflow_payload,
)
from app.modules.orchestration.checkpointer import PostgresWorkflowCheckpointSaver
from app.modules.orchestration.schemas import AgentResult, WorkflowState
from app.modules.policy_engine.decision_service import PolicyDecisionService
from app.modules.policy_engine.schemas import ActionType


class AnalyticalAgent(Protocol):
    """Protocol for bounded S5 analytical agents."""

    agent_id: str

    def run(
        self,
        *,
        session: Session,
        context: AuthenticatedContext,
        vendor_id: UUID | None,
        params: dict[str, Any],
    ) -> AgentResult: ...


def default_agent_map() -> dict[str, AnalyticalAgent]:
    """Return the default bounded S5 analytical agent registry."""
    return {
        "contract_agent": ContractAnalysisAgent(),
        "spend_agent": SpendAnalysisAgent(),
        "usage_agent": UsageAnalysisAgent(),
        "renewal_agent": RenewalAnalysisAgent(),
        "sla_agent": SLAAnalysisAgent(),
    }


def agents_for_workflow_type(workflow_type: str) -> list[str]:
    """Map workflow_type to the ordered list of bounded agent IDs to execute."""
    mapping: dict[str, list[str]] = {
        "CONTRACT_ANALYSIS": ["contract_agent"],
        "SPEND_ANALYSIS": ["spend_agent"],
        "USAGE_ANALYSIS": ["usage_agent"],
        "RENEWAL_ANALYSIS": ["renewal_agent"],
        "SLA_ANALYSIS": ["sla_agent"],
        "FULL_GOVERNANCE_REVIEW": [
            "contract_agent",
            "spend_agent",
            "usage_agent",
            "renewal_agent",
            "sla_agent",
        ],
    }
    return mapping[workflow_type]


def build_workflow_graph(
    *,
    session: Session,
    context: AuthenticatedContext,
    workflow_id: UUID,
    checkpointer: PostgresWorkflowCheckpointSaver,
    agent_overrides: dict[str, AnalyticalAgent] | None = None,
) -> Any:
    """Compile a tenant-scoped LangGraph StateGraph with PostgreSQL checkpointing."""
    agents = default_agent_map()
    if agent_overrides:
        agents.update(agent_overrides)

    def run_agents_node(state: WorkflowState) -> dict[str, Any]:
        vendor_uuid = UUID(state.vendor_id) if state.vendor_id else None
        agent_ids = agents_for_workflow_type(state.workflow_type)
        attempt = state.retry_count + 1
        collected_results: list[dict[str, Any]] = []
        collected_evidence: list[dict[str, Any]] = []
        collected_warnings: list[str] = []
        collected_actions: list[dict[str, Any]] = []
        had_failure = False

        for aid in agent_ids:
            agent = agents[aid]
            try:
                res = agent.run(
                    session=session,
                    context=context,
                    vendor_id=vendor_uuid,
                    params=state.input_parameters,
                )
            except Exception as exc:
                had_failure = True
                res = AgentResult(
                    task_id=uuid4(),
                    tenant_id=context.tenant_id,
                    agent_id=aid,
                    status="FAILED",
                    structured_result={},
                    evidence_references=[],
                    confidence=0.0,
                    warnings=[f"Agent '{aid}' failed: {exc}"],
                    proposed_actions=[],
                    created_at=datetime.now(UTC),
                )

            if res.status in {"FAILED", "TIMED_OUT"}:
                had_failure = True

            sanitized_res = sanitize_workflow_payload(res.model_dump(mode="json"))
            task_rec = AgentTaskRecord(
                id=res.task_id,
                tenant_id=context.tenant_id,
                workflow_id=workflow_id,
                agent_id=res.agent_id,
                status=res.status,
                input_json=sanitize_workflow_payload(state.input_parameters),
                result_json=sanitized_res["structured_result"],
                evidence_references_json=sanitized_res["evidence_references"],
                warnings_json=sanitized_res["warnings"],
                proposed_actions_json=sanitized_res["proposed_actions"],
                confidence=res.confidence,
                attempt_number=attempt,
                executed_at=res.created_at,
            )
            session.add(task_rec)
            session.flush()

            collected_results.append(sanitized_res)
            collected_evidence.extend(sanitized_res["evidence_references"])
            collected_warnings.extend(sanitized_res["warnings"])
            collected_actions.extend(sanitized_res["proposed_actions"])

        next_retry = state.retry_count + 1 if had_failure else state.retry_count
        return {
            "current_node": "run_agents",
            "agent_results": collected_results,
            "evidence_references": collected_evidence,
            "warnings": collected_warnings,
            "proposed_actions": collected_actions,
            "retry_count": next_retry,
            "error_code": "AGENT_EXECUTION_FAILED" if had_failure else None,
            "error_message": (
                collected_warnings[0] if had_failure and collected_warnings else None
            ),
        }

    def route_after_agents(state: WorkflowState) -> str:
        statuses = {r.get("status") for r in state.agent_results}
        if statuses & {"FAILED", "TIMED_OUT"}:
            if state.retry_count <= state.max_retries:
                return "retry"
            return "failed"
        if "INSUFFICIENT_EVIDENCE" in statuses and not state.proposed_actions:
            return "insufficient_evidence"
        if "NEEDS_REVIEW" in statuses and not state.proposed_actions:
            return "needs_review"
        if state.proposed_actions:
            return "evaluate_policy"
        return "completed"

    def evaluate_policy_node(state: WorkflowState) -> dict[str, Any]:
        action = state.proposed_actions[0]
        decision_svc = PolicyDecisionService(session=session, context=context)
        vendor_uuid = UUID(str(action["vendor_id"])) if action.get("vendor_id") else None
        decision = decision_svc.evaluate_action(
            actor_id=str(action["actor_id"]),
            actor_type="AGENT",
            action_type=cast(ActionType, str(action["action_type"])),
            vendor_id=vendor_uuid,
            resource_type=str(action["resource_type"]),
            resource_id=str(action["resource_id"]),
            proposed_parameters=dict(action.get("proposed_parameters", {})),
            context_data=dict(action.get("context_data", {})),
        )
        return {
            "current_node": "evaluate_policy",
            "routing_outcome": decision.outcome,
            "policy_decision": {
                "id": str(decision.id),
                "outcome": decision.outcome,
                "reason_codes": decision.reason_codes,
                "evaluated_policies": decision.evaluated_policies_json,
            },
        }

    def route_after_policy(state: WorkflowState) -> str:
        outcome = state.routing_outcome
        if outcome == "ALLOW":
            return "completed"
        if outcome == "STEP_UP":
            return "route_to_approval"
        if outcome == "RETRIEVE_MORE":
            return "insufficient_evidence"
        return "needs_review"

    def route_to_approval_node(state: WorkflowState) -> dict[str, Any]:
        assert state.policy_decision is not None
        decision_id = UUID(str(state.policy_decision["id"]))
        approval_svc = ApprovalService(session=session, context=context)
        try:
            approval, _ = approval_svc.create_approval_request(
                decision_id=decision_id,
                comment="Created by LangGraph orchestration for STEP_UP policy decision.",
            )
        except ApprovalServiceError as exc:
            return {
                "current_node": "route_to_approval",
                "status": "FAILED",
                "error_code": exc.code,
                "error_message": exc.message,
            }
        return {
            "current_node": "route_to_approval",
            "status": "AWAITING_APPROVAL",
            "approval_request": {
                "id": str(approval.id),
                "status": approval.status,
                "payload_hash": approval.payload_hash,
            },
        }

    def handle_failure_node(state: WorkflowState) -> dict[str, Any]:
        _ = state
        return {"current_node": "handle_failure", "status": "FAILED"}

    def handle_insufficient_node(state: WorkflowState) -> dict[str, Any]:
        _ = state
        return {
            "current_node": "handle_insufficient_evidence",
            "status": "INSUFFICIENT_EVIDENCE",
        }

    def mark_needs_review_node(state: WorkflowState) -> dict[str, Any]:
        _ = state
        return {"current_node": "mark_needs_review", "status": "NEEDS_REVIEW"}

    def finalize_completed_node(state: WorkflowState) -> dict[str, Any]:
        _ = state
        return {"current_node": "finalize_completed", "status": "COMPLETED"}

    builder = StateGraph(WorkflowState)
    builder.add_node("run_agents", run_agents_node)
    builder.add_node("evaluate_policy", evaluate_policy_node)
    builder.add_node("route_to_approval", route_to_approval_node)
    builder.add_node("handle_failure", handle_failure_node)
    builder.add_node("handle_insufficient_evidence", handle_insufficient_node)
    builder.add_node("mark_needs_review", mark_needs_review_node)
    builder.add_node("finalize_completed", finalize_completed_node)

    builder.set_entry_point("run_agents")
    builder.add_conditional_edges(
        "run_agents",
        route_after_agents,
        {
            "retry": "run_agents",
            "failed": "handle_failure",
            "insufficient_evidence": "handle_insufficient_evidence",
            "needs_review": "mark_needs_review",
            "evaluate_policy": "evaluate_policy",
            "completed": "finalize_completed",
        },
    )
    builder.add_conditional_edges(
        "evaluate_policy",
        route_after_policy,
        {
            "completed": "finalize_completed",
            "route_to_approval": "route_to_approval",
            "insufficient_evidence": "handle_insufficient_evidence",
            "needs_review": "mark_needs_review",
        },
    )
    builder.add_edge("route_to_approval", END)
    builder.add_edge("handle_failure", END)
    builder.add_edge("handle_insufficient_evidence", END)
    builder.add_edge("mark_needs_review", END)
    builder.add_edge("finalize_completed", END)

    return builder.compile(checkpointer=checkpointer)
