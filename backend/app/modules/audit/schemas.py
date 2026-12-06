"""Pydantic schemas for the Phase 9 Tamper-Evident Audit Ledger & Evidence Graph."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class AuditEventResponse(BaseModel):
    """Sanitized, hash-chained audit event record."""

    id: UUID
    tenant_id: UUID
    seq_num: int
    actor_id: str
    event_type: str
    entity_type: str
    entity_id: str
    payload_json: dict[str, Any]
    payload_hash: str
    prev_hash: str
    event_hash: str
    occurred_at: datetime
    created_at: datetime


class AuditEventListResponse(BaseModel):
    """Paginated list of tenant-scoped audit events."""

    items: list[AuditEventResponse]
    total: int
    limit: int
    offset: int


class AuditChainVerifyResponse(BaseModel):
    """Result of verifying a tenant's SHA-256 hash-chained audit ledger."""

    valid: bool
    checked_events: int
    head_seq_num: int | None
    head_event_hash: str | None
    failure_reason: str | None = None
    failed_seq_num: int | None = None


class EvidenceLineageResponse(BaseModel):
    """Complete end-to-end traceability graph for an execution."""

    execution: dict[str, Any]
    verification_records: list[dict[str, Any]]
    authorization_token: dict[str, Any] | None
    approval: dict[str, Any] | None
    decision: dict[str, Any] | None
    policies: list[dict[str, Any]]
    obligations: list[dict[str, Any]]
    documents: list[dict[str, Any]]
    audit_events: list[AuditEventResponse]
