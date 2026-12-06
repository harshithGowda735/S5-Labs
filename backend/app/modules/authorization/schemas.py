"""Pydantic v2 schemas for payload-bound human approval workflows."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

ApprovalStatus = Literal["PENDING", "APPROVED", "REJECTED", "EXPIRED", "CANCELLED"]
ApprovalEventType = Literal["REQUESTED", "APPROVED", "REJECTED", "EXPIRED", "CANCELLED"]


class ApprovalCreateRequest(BaseModel):
    """Request to open a human approval workflow for a STEP_UP policy decision."""

    decision_id: UUID
    expires_in_seconds: int = Field(default=3600, ge=1, le=604800)
    comment: str | None = Field(default=None, max_length=2000)


class ApprovalApproveRequest(BaseModel):
    """Payload-bound approval confirmation requiring matching payload_hash and comment."""

    payload_hash: str = Field(min_length=64, max_length=64)
    comment: str = Field(min_length=1, max_length=2000)


class ApprovalRejectRequest(BaseModel):
    """Rejection payload requiring an explicit reason/comment."""

    comment: str = Field(min_length=1, max_length=2000)


class ApprovalCancelRequest(BaseModel):
    """Optional comment when cancelling a pending approval request."""

    comment: str | None = Field(default=None, max_length=2000)


class ApprovalEventResponse(BaseModel):
    """Immutable audit event in an approval request's history."""

    id: UUID
    approval_id: UUID
    decision_id: UUID
    event_type: ApprovalEventType
    actor_user_id: UUID
    comment: str | None
    payload_hash: str
    occurred_at: datetime


class ApprovalResponse(BaseModel):
    """API representation of a payload-bound human approval request."""

    id: UUID
    tenant_id: UUID
    decision_id: UUID
    vendor_id: UUID | None
    requester_user_id: UUID
    actor_id: str
    action_type: str
    resource_type: str
    resource_id: str
    payload_hash: str
    proposed_action: dict[str, Any]
    evaluated_policies: list[dict[str, Any]]
    evidence_references: list[dict[str, Any]]
    status: ApprovalStatus
    expires_at: datetime
    decided_by_user_id: UUID | None
    decided_at: datetime | None
    decision_comment: str | None
    created_at: datetime


class ApprovalDetailResponse(BaseModel):
    """Approval request together with its immutable event history."""

    approval: ApprovalResponse
    events: list[ApprovalEventResponse]


class ApprovalListResponse(BaseModel):
    """Filtered list of tenant-owned approval requests."""

    total: int
    approvals: list[ApprovalResponse]


TokenStatus = Literal["ISSUED", "REDEEMED", "EXPIRED", "REVOKED"]


class TokenIssueRequest(BaseModel):
    """Request to issue a short-lived single-use Ed25519 authorization token."""

    decision_id: UUID
    approval_id: UUID | None = None
    ttl_seconds: int | None = Field(default=None, ge=5, le=900)


class TokenVerifyOrRedeemRequest(BaseModel):
    """Request to verify or atomically redeem a signed authorization token."""

    signed_token: str = Field(min_length=10)
    expected_actor_id: str = Field(min_length=1, max_length=128)
    expected_action_type: str = Field(min_length=1, max_length=64)
    expected_vendor_id: UUID | None = None
    expected_resource_type: str = Field(min_length=1, max_length=64)
    expected_resource_id: str = Field(min_length=1, max_length=128)
    expected_payload: dict[str, Any] = Field(default_factory=dict)


class AuthorizationTokenMetadataResponse(BaseModel):
    """Non-sensitive token metadata (never exposes private keys or raw token)."""

    authorization_id: UUID
    tenant_id: UUID
    decision_id: UUID
    approval_id: UUID | None
    vendor_id: UUID | None
    actor_id: str
    action_type: str
    resource_type: str
    resource_id: str
    payload_hash: str
    context_hash: str
    key_id: str
    status: TokenStatus
    issued_at: datetime
    expires_at: datetime
    redeemed_at: datetime | None
    redeemed_by_actor_id: str | None


class TokenIssueResponse(BaseModel):
    """Returned once upon issuance; signed_token is not stored in the database."""

    signed_token: str
    token: AuthorizationTokenMetadataResponse


class TokenVerificationResponse(BaseModel):
    """Verification or atomic redemption result."""

    valid: bool
    token: AuthorizationTokenMetadataResponse


class SigningKeyMetadataResponse(BaseModel):
    """Public signing-key metadata only (private keys are never exposed)."""

    key_id: str
    algorithm: str
    public_key_pem: str
    key_status: str


class SigningKeyListResponse(BaseModel):
    """List of trusted public signing keys."""

    keys: list[SigningKeyMetadataResponse]
