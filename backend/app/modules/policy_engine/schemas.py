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
