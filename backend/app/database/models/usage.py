"""Usage import batch and historical SaaS usage snapshot ORM models for Phase 3."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class UsageImportBatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracks provenance and row-level validation outcomes for a usage CSV import."""

    __tablename__ = "usage_import_batches"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_usage_batches_tenant_id_id"),
        CheckConstraint(
            "status IN ('COMPLETED', 'PARTIAL', 'FAILED')",
            name="ck_usage_import_batches_status",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    imported_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="COMPLETED")
    errors_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=list,
    )


class UsageSnapshot(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Historical point-in-time SaaS seat & user utilization snapshot."""

    __tablename__ = "usage_snapshots"
    __table_args__ = (
        CheckConstraint("purchased_seats >= 0", name="ck_usage_snapshots_purchased_non_neg"),
        CheckConstraint("assigned_seats >= 0", name="ck_usage_snapshots_assigned_non_neg"),
        CheckConstraint("active_users >= 0", name="ck_usage_snapshots_active_non_neg"),
        CheckConstraint("dormant_users >= 0", name="ck_usage_snapshots_dormant_non_neg"),
        CheckConstraint(
            "assigned_seats <= purchased_seats",
            name="ck_usage_snapshots_assigned_le_purchased",
        ),
        CheckConstraint(
            "active_users + dormant_users <= assigned_seats",
            name="ck_usage_snapshots_users_le_assigned",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            name="fk_usage_snapshots_tenant_vendor",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "import_batch_id"],
            ["usage_import_batches.tenant_id", "usage_import_batches.id"],
            name="fk_usage_snapshots_tenant_batch",
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("vendors.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    import_batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("usage_import_batches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    purchased_seats: Mapped[int] = mapped_column(Integer, nullable=False)
    assigned_seats: Mapped[int] = mapped_column(Integer, nullable=False)
    active_users: Mapped[int] = mapped_column(Integer, nullable=False)
    dormant_users: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=dict,
    )
