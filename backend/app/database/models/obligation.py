"""ORM models for P2-004 structured contract obligation extraction and validation."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ObligationExtractionRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracks each structured obligation extraction run for a tenant-owned document."""

    __tablename__ = "obligation_extraction_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_obligation_runs_tenant_id_id"),
        CheckConstraint(
            "status IN ('RUNNING', 'COMPLETED', 'FAILED')",
            name="ck_obligation_runs_status",
        ),
        Index(
            "uq_one_active_obligation_run_per_doc",
            "tenant_id",
            "document_id",
            unique=True,
            postgresql_where=text("status = 'RUNNING'"),
        ),
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            name="fk_obligation_runs_tenant_document",
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="RUNNING")
    lease_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    provider_name: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    input_page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    obligations_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unresolved_fields: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=list,
    )
    warnings: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=list,
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    obligations: Mapped[list["ContractObligation"]] = relationship(
        back_populates="extraction_run",
        foreign_keys="[ContractObligation.extraction_run_id]",
        passive_deletes=True,
    )


class ContractObligation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Evidence-backed contractual obligation awaiting or completing human validation."""

    __tablename__ = "contract_obligations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_contract_obligations_tenant_id_id"),
        UniqueConstraint("tenant_id", "id", name="uq_contract_obligations_tenant_id_id"),
        CheckConstraint(
            "validation_status IN ('PENDING_REVIEW', 'VALIDATED', 'REJECTED', 'NEEDS_CORRECTION')",
            name="ck_contract_obligations_validation_status",
        ),
        CheckConstraint(
            "source_attribution IN ('EXPLICIT', 'INFERRED', 'UNRESOLVED')",
            name="ck_contract_obligations_source_attribution",
        ),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0.0 AND confidence_score <= 1.0)",
            name="ck_contract_obligations_confidence_range",
        ),
        CheckConstraint("version >= 1", name="ck_contract_obligations_version_positive"),
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            name="fk_contract_obligations_tenant_document",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "document_page_id"],
            ["document_pages.tenant_id", "document_pages.id"],
            name="fk_contract_obligations_tenant_page",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "extraction_run_id"],
            ["obligation_extraction_runs.tenant_id", "obligation_extraction_runs.id"],
            name="fk_contract_obligations_tenant_run",
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_page_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("document_pages.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    extraction_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("obligation_extraction_runs.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    obligation_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    extracted_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_value: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=True,
    )
    # EXPLICIT | INFERRED | UNRESOLVED
    source_attribution: Mapped[str] = mapped_column(String(32), nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    evidence_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_extraction_method: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    # PENDING_REVIEW | VALIDATED | REJECTED | NEEDS_CORRECTION
    validation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING_REVIEW", index=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true(), index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    validated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    extracted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    warnings: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
        default=list,
    )

    extraction_run: Mapped["ObligationExtractionRun"] = relationship(
        back_populates="obligations",
        foreign_keys=[extraction_run_id],
    )
