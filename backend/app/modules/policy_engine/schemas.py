"""Pydantic v2 schemas for compiled versioned policies and lifecycle transitions."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

PolicyType = Literal[
    "SEAT_COMMITMENT_FLOOR",
    "SEAT_ENTITLEMENT_CAP",
    "SPEND_CAP",
    "PAYMENT_TERMS",
    "RENEWAL_NOTICE_WINDOW",
    "CONTRACT_TERM",
    "TERMINATION_GUARD",
    "SLA_THRESHOLD",
]

PolicyStatus = Literal["DRAFT", "PENDING_APPROVAL", "APPROVED", "ACTIVE", "INACTIVE"]
PolicyVersionStatus = Literal[
    "DRAFT",
    "PENDING_APPROVAL",
    "APPROVED",
    "ACTIVE",
    "SUPERSEDED",
    "REJECTED",
    "INACTIVE",
]


class CompileObligationRequest(BaseModel):
    """Optional overrides/effective dates when compiling a validated obligation."""

    effective_from: date | None = None
    effective_until: date | None = None


class PolicyDecisionActionRequest(BaseModel):
    """Human review/approval/rejection/deactivation notes payload."""

    review_notes: str | None = Field(default=None, max_length=2000)


class PolicyVersionResponse(BaseModel):
    """API representation of an immutable compiled policy version."""

    id: UUID
    tenant_id: UUID
    policy_id: UUID
    version_num: int
    source_obligation_id: UUID
    source_document_id: UUID
    source_page_number: int
    vendor_id: UUID | None
    policy_type: str
    status: str
    parameters_json: dict[str, Any]
    effective_from: date | None
    effective_until: date | None
    compilation_metadata: dict[str, Any]
    compiled_by_user_id: UUID
    compiled_at: datetime
    approved_by_user_id: UUID | None
    approved_at: datetime | None
    activated_by_user_id: UUID | None
    activated_at: datetime | None
    deactivated_by_user_id: UUID | None
    deactivated_at: datetime | None
    review_notes: str | None
    created_at: datetime


class PolicySummaryResponse(BaseModel):
    """Summary of a tenant-scoped policy header."""

    id: UUID
    tenant_id: UUID
    vendor_id: UUID | None
    policy_type: str
    policy_key: str
    status: str
    active_version_id: UUID | None
    latest_version_num: int
    created_at: datetime
    updated_at: datetime


class PolicyDetailResponse(BaseModel):
    """Policy header together with its full version history."""

    policy: PolicySummaryResponse
    versions: list[PolicyVersionResponse]


class PolicyListResponse(BaseModel):
    """Paginated list of tenant-scoped policies."""

    total: int
    policies: list[PolicySummaryResponse]


class PolicyVersionListResponse(BaseModel):
    """Version history for a single policy."""

    policy_id: UUID
    total: int
    versions: list[PolicyVersionResponse]


ActionType = Literal[
    "INVOICE_PAYMENT",
    "SEAT_MODIFICATION",
    "RENEWAL_NOTICE",
    "TERMINATION_NOTICE",
    "SLA_CREDIT_CLAIM",
]
ActorType = Literal["USER", "AGENT", "SYSTEM"]
PolicyOutcome = Literal["ALLOW", "STEP_UP", "RETRIEVE_MORE", "BLOCK"]


class PolicyDecisionRequest(BaseModel):
    """Structured decision request evaluated against active, approved tenant policies."""

    actor_id: str = Field(min_length=1, max_length=128)
    actor_type: ActorType = "AGENT"
    action_type: ActionType
    vendor_id: UUID | None = None
    resource_type: str = Field(min_length=1, max_length=64)
    resource_id: str = Field(min_length=1, max_length=128)
    proposed_parameters: dict[str, Any] = Field(default_factory=dict)
    context_data: dict[str, Any] = Field(default_factory=dict)
    evaluation_date: date | None = None


class EvaluatedPolicyRef(BaseModel):
    """Snapshot of one policy version evaluated during a decision."""

    policy_id: UUID
    policy_version_id: UUID
    version_num: int
    policy_type: str
    rule_outcome: PolicyOutcome
    reason_code: str
    source_obligation_id: UUID
    source_document_id: UUID
    source_page_number: int


class PolicyDecisionResponse(BaseModel):
    """Immutable audit record of a deterministic policy evaluation."""

    id: UUID
    tenant_id: UUID
    vendor_id: UUID | None
    actor_id: str
    actor_type: str
    action_type: str
    resource_type: str
    resource_id: str
    input_digest: str
    outcome: PolicyOutcome
    reason_codes: list[str]
    evaluated_policies: list[dict[str, Any]]
    matched_conditions: list[dict[str, Any]]
    evidence_references: list[dict[str, Any]]
    evaluated_at: datetime
    created_at: datetime


class PolicyDecisionListResponse(BaseModel):
    """Filtered list of immutable tenant-owned policy decisions."""

    total: int
    decisions: list[PolicyDecisionResponse]
