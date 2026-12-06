"""Execution Gateway and read-back verification ORM models (Phase 8)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ExecutionRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persistent, idempotent record of an authorized action execution attempt."""

    __tablename__ = "execution_records"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "id",
            name="uq_execution_records_tenant_id_id",
        ),
        UniqueConstraint(
            "tenant_id",
            "idempotency_key",
            name="uq_execution_records_tenant_idempotency",
        ),
        UniqueConstraint(
            "authorization_id",
            name="uq_execution_records_authorization_id",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED', 'UNKNOWN')",
            name="ck_execution_records_status",
        ),
        CheckConstraint(
            "verification_status IN ('PENDING', 'PROVEN', 'VERIFIED', "
            "'MISMATCH', 'FAILED', 'INCONCLUSIVE', 'UNVERIFIED')",
            name="ck_execution_records_verification_status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "authorization_id"],
            ["authorization_tokens.tenant_id", "authorization_tokens.id"],
            name="fk_exec_records_tenant_token",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "decision_id"],
            ["policy_decisions.tenant_id", "policy_decisions.id"],
            name="fk_exec_records_tenant_decision",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "approval_id"],
            ["approvals.tenant_id", "approvals.id"],
            name="fk_exec_records_tenant_approval",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            name="fk_exec_records_tenant_vendor",
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    authorization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("authorization_tokens.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("policy_decisions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    approval_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("approvals.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("vendors.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    adapter_name: Mapped[str] = mapped_column(String(64), nullable=False)
    external_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING", index=True
    )
    result_metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExecutionEvent(UUIDPrimaryKeyMixin, Base):
    """Immutable append-only audit history of execution & verification state transitions."""

    __tablename__ = "execution_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('CREATED', 'RUNNING', 'SUCCEEDED', 'FAILED', "
            "'UNKNOWN', 'VERIFIED', 'VERIFICATION_MISMATCH', 'VERIFICATION_FAILED')",
            name="ck_execution_events_type",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "execution_id"],
            ["execution_records.tenant_id", "execution_records.id"],
            name="fk_exec_events_tenant_execution",
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("execution_records.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class VerificationRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Independent read-back verification result for an executed action."""

    __tablename__ = "verification_records"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('PENDING', 'PROVEN', 'VERIFIED', "
            "'MISMATCH', 'FAILED', 'INCONCLUSIVE', 'UNVERIFIED')",
            name="ck_verification_records_status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "execution_id"],
            ["execution_records.tenant_id", "execution_records.id"],
            name="fk_verif_records_tenant_execution",
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("execution_records.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    adapter_name: Mapped[str] = mapped_column(String(64), nullable=False)
    verification_method: Mapped[str] = mapped_column(
        String(64), nullable=False, default="ADAPTER_READ_BACK"
    )
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    readback_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    mismatch_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_by_actor_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
