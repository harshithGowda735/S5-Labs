"""Pydantic v2 contracts for LangGraph WorkflowState and S5 AgentResult envelopes."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

AgentTaskStatus = Literal[
    "SUCCEEDED",
    "NEEDS_REVIEW",
    "INSUFFICIENT_EVIDENCE",
    "FAILED",
    "TIMED_OUT",
]

WorkflowStatus = Literal[
    "PENDING",
    "RUNNING",
    "NEEDS_REVIEW",
    "AWAITING_APPROVAL",
    "COMPLETED",
    "INSUFFICIENT_EVIDENCE",
    "FAILED",
    "CANCELLED",
]

WorkflowType = Literal[
    "CONTRACT_ANALYSIS",
    "SPEND_ANALYSIS",
    "USAGE_ANALYSIS",
    "RENEWAL_ANALYSIS",
    "SLA_ANALYSIS",
    "FULL_GOVERNANCE_REVIEW",
]


class EvidenceRef(BaseModel):
    """Structured provenance reference linking an agent finding to source records."""

    source_type: str
    record_id: str
    document_id: str | None = None
    page_number: int | None = None
    excerpt: str | None = None


class ProposedAction(BaseModel):
    """Unapproved action intent proposed by an analytical agent (never pre-authorized)."""

    action_type: str
    actor_id: str
    vendor_id: UUID | None = None
    resource_type: str
    resource_id: str
    proposed_parameters: dict[str, Any] = Field(default_factory=dict)
    context_data: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""


class AgentResult(BaseModel):
    """Mandatory S5 AgentResult envelope (AGENTS.md Section 2)."""

    task_id: UUID
    tenant_id: UUID
    agent_id: str
    status: AgentTaskStatus
    structured_result: dict[str, Any] = Field(default_factory=dict)
    evidence_references: list[EvidenceRef] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)
    proposed_actions: list[ProposedAction] = Field(default_factory=list)
    created_at: datetime


class WorkflowState(BaseModel):
    """Typed shared LangGraph state persisted across nodes and checkpoints."""

    workflow_id: str
    tenant_id: str
    vendor_id: str | None = None
    workflow_type: WorkflowType
    actor_user_id: str
    correlation_id: str
    status: WorkflowStatus = "RUNNING"
    current_node: str = "start"
    input_parameters: dict[str, Any] = Field(default_factory=dict)
    agent_results: list[dict[str, Any]] = Field(default_factory=list)
    evidence_references: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    proposed_actions: list[dict[str, Any]] = Field(default_factory=list)
    policy_decision: dict[str, Any] | None = None
    approval_request: dict[str, Any] | None = None
    routing_outcome: str = "PENDING"
    retry_count: int = 0
    max_retries: int = 1
    error_code: str | None = None
    error_message: str | None = None


class WorkflowStartRequest(BaseModel):
    """API request to start a LangGraph analytical/governance workflow."""

    workflow_type: WorkflowType
    vendor_id: UUID | None = None
    input_parameters: dict[str, Any] = Field(default_factory=dict)
    max_retries: int = Field(default=1, ge=0, le=3)


class AgentTaskResponse(BaseModel):
    """API representation of an executed agent task."""

    id: UUID
    tenant_id: UUID
    workflow_id: UUID
    agent_id: str
    status: AgentTaskStatus
    result_json: dict[str, Any]
    evidence_references_json: list[dict[str, Any]]
    warnings_json: list[str]
    proposed_actions_json: list[dict[str, Any]]
    confidence: float
    attempt_number: int
    executed_at: datetime


class WorkflowResponse(BaseModel):
    """API representation of a LangGraph workflow run."""

    id: UUID
    tenant_id: UUID
    vendor_id: UUID | None
    workflow_type: str
    status: WorkflowStatus
    current_node: str | None
    idempotency_key: str
    correlation_id: str
    state_json: dict[str, Any]
    proposed_actions_json: list[dict[str, Any]]
    policy_decision_id: UUID | None
    approval_id: UUID | None
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class WorkflowDetailResponse(BaseModel):
    """Workflow details together with agent tasks and checkpoint count."""

    workflow: WorkflowResponse
    agent_tasks: list[AgentTaskResponse]
    checkpoint_count: int


class WorkflowListResponse(BaseModel):
    """Paginated list of tenant-scoped workflows."""

    items: list[WorkflowResponse]
    total: int
    limit: int
    offset: int
