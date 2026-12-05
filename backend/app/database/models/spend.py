"""Spend import batch and spend record ORM models for Phase 3."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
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


class SpendImportBatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracks provenance and row-level validation outcomes for a spend CSV import."""

    __tablename__ = "spend_import_batches"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_spend_batches_tenant_id_id"),
        CheckConstraint(
            "status IN ('COMPLETED', 'PARTIAL', 'FAILED')",
            name="ck_spend_import_batches_status",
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
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="CSV")
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    imported_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="COMPLETED")
    errors_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=list,
    )


class SpendRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Imported invoice/spend line item with duplicate fingerprint and provenance."""

    __tablename__ = "spend_records"
    __table_args__ = (
        CheckConstraint("amount_minor >= 0", name="ck_spend_records_amount_non_negative"),
        CheckConstraint(
            "payment_status IN ('PENDING', 'PAID', 'OVERDUE', 'DISPUTED', 'VOID')",
            name="ck_spend_records_payment_status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            name="fk_spend_records_tenant_vendor",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "import_batch_id"],
            ["spend_import_batches.tenant_id", "spend_import_batches.id"],
            name="fk_spend_records_tenant_batch",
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
        ForeignKey("spend_import_batches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    vendor_name_raw: Mapped[str] = mapped_column(String(255), nullable=False)
    invoice_number: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    payment_status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source_system: Mapped[str] = mapped_column(String(64), nullable=False, default="CSV_IMPORT")
    duplicate_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    is_potential_duplicate: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    duplicate_of_record_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("spend_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    raw_payload: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=dict,
    )
