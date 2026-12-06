"""Pydantic schemas for the Phase 8 Secure Execution Gateway."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

ExecutionStatus = Literal["PENDING", "RUNNING", "SUCCEEDED", "FAILED", "UNKNOWN"]
VerificationStatus = Literal[
    "PENDING", "PROVEN", "VERIFIED", "MISMATCH", "FAILED", "INCONCLUSIVE", "UNVERIFIED"
]


class ExecutionRequest(BaseModel):
    """Request to execute an authorized action through the Execution Gateway."""

    signed_token: str = Field(min_length=10)
    actor_id: str = Field(min_length=1, max_length=128)
    action_type: str = Field(min_length=1, max_length=64)
    vendor_id: UUID | None = None
    resource_type: str = Field(min_length=1, max_length=64)
    resource_id: str = Field(min_length=1, max_length=128)
    payload: dict[str, Any] = Field(default_factory=dict)
    context_data: dict[str, Any] = Field(default_factory=dict)


class ExecutionRecordResponse(BaseModel):
    """Sanitized execution record (never exposes raw tokens or credentials)."""

    id: UUID
    tenant_id: UUID
    authorization_id: UUID
    decision_id: UUID
    approval_id: UUID | None
    vendor_id: UUID | None
    idempotency_key: str
    actor_id: str
    action_type: str
    resource_type: str
    resource_id: str
    payload_hash: str
    context_hash: str
    request_hash: str
    adapter_name: str
    external_reference: str | None
    status: ExecutionStatus
    verification_status: VerificationStatus
    result_metadata_json: dict[str, Any]
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ExecutionEventResponse(BaseModel):
    """Immutable audit event for an execution attempt."""

    id: UUID
    tenant_id: UUID
    execution_id: UUID
    event_type: str
    actor_id: str
    details_json: dict[str, Any]
    occurred_at: datetime


class VerificationRecordResponse(BaseModel):
    """Independent read-back verification record."""

    id: UUID
    tenant_id: UUID
    execution_id: UUID
    adapter_name: str
    verification_method: str
    verification_status: VerificationStatus
    readback_json: dict[str, Any]
    evidence_json: dict[str, Any]
    mismatch_details: str | None
    verified_by_actor_id: str | None
    verified_at: datetime


class ExecutionDetailResponse(BaseModel):
    """Execution record together with its immutable event history."""

    execution: ExecutionRecordResponse
    events: list[ExecutionEventResponse]


class ExecutionListResponse(BaseModel):
    """Paginated list of tenant-scoped execution records."""

    items: list[ExecutionRecordResponse]
    total: int
    limit: int
    offset: int


class ExecutionVerificationResponse(BaseModel):
    """Execution verification status and full read-back history."""

    execution_id: UUID
    execution_status: ExecutionStatus
    verification_status: VerificationStatus
    records: list[VerificationRecordResponse]
