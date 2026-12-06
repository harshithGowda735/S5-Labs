"""Public signing-key metadata and single-use authorization token ORM models (Phase 7)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SigningKeyRecord(TimestampMixin, Base):
    """Stores Ed25519 PUBLIC key metadata only (private keys are never persisted in DB)."""

    __tablename__ = "signing_keys"
    __table_args__ = (
        CheckConstraint(
            "key_status IN ('ACTIVE', 'ROTATED', 'REVOKED')",
            name="ck_signing_keys_status",
        ),
    )

    key_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    algorithm: Mapped[str] = mapped_column(String(32), nullable=False, default="Ed25519")
    public_key_pem: Mapped[str] = mapped_column(Text, nullable=False)
    key_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuthorizationTokenRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracks single-use Ed25519 authorization token issuance and atomic redemption."""

    __tablename__ = "authorization_tokens"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_authorization_tokens_tenant_id_id"),
        CheckConstraint(
            "status IN ('ISSUED', 'REDEEMED', 'EXPIRED', 'REVOKED')",
            name="ck_authorization_tokens_status",
        ),
        CheckConstraint(
            "expires_at > issued_at",
            name="ck_authorization_tokens_expiry_gt_issued",
        ),
        Index(
            "uq_one_redeemed_token_per_approval",
            "tenant_id",
            "approval_id",
            unique=True,
            postgresql_where=text("approval_id IS NOT NULL AND status = 'REDEEMED'"),
        ),
        ForeignKeyConstraint(
            ["tenant_id", "decision_id"],
            ["policy_decisions.tenant_id", "policy_decisions.id"],
            name="fk_authz_tokens_tenant_decision",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "approval_id"],
            ["approvals.tenant_id", "approvals.id"],
            name="fk_authz_tokens_tenant_approval",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            name="fk_authz_tokens_tenant_vendor",
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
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
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    key_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("signing_keys.key_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    nonce: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    token_digest: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ISSUED", index=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    redeemed_by_actor_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
