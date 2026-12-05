"""harden_obligations_lease_constraints_and_versioning

Revision ID: d7b576d4f4f5
Revises: 034f6f608d29
Create Date: 2026-12-05 23:00:05.987225

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d7b576d4f4f5"
down_revision: str | Sequence[str] | None = "034f6f608d29"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply schema upgrade."""
    op.create_unique_constraint(
        "uq_documents_tenant_id_id", "documents", ["tenant_id", "id"]
    )
    op.create_unique_constraint(
        "uq_document_pages_tenant_id_id", "document_pages", ["tenant_id", "id"]
    )
    op.create_unique_constraint(
        "uq_obligation_runs_tenant_id_id", "obligation_extraction_runs", ["tenant_id", "id"]
    )

    op.add_column(
        "obligation_extraction_runs", sa.Column("lease_id", sa.Uuid(), nullable=True)
    )
    op.add_column(
        "obligation_extraction_runs",
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_one_active_obligation_run_per_doc",
        "obligation_extraction_runs",
        ["tenant_id", "document_id"],
        unique=True,
        postgresql_where=sa.text("status = 'RUNNING'"),
    )
    op.create_foreign_key(
        "fk_obligation_runs_tenant_document",
        "obligation_extraction_runs",
        "documents",
        ["tenant_id", "document_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_obligation_runs_status",
        "obligation_extraction_runs",
        "status IN ('RUNNING', 'COMPLETED', 'FAILED')",
    )

    op.add_column(
        "contract_obligations",
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.add_column(
        "contract_obligations",
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
    )
    op.create_index(
        op.f("ix_contract_obligations_is_active"),
        "contract_obligations",
        ["is_active"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_contract_obligations_tenant_document",
        "contract_obligations",
        "documents",
        ["tenant_id", "document_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_contract_obligations_tenant_page",
        "contract_obligations",
        "document_pages",
        ["tenant_id", "document_page_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_contract_obligations_tenant_run",
        "contract_obligations",
        "obligation_extraction_runs",
        ["tenant_id", "extraction_run_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_contract_obligations_validation_status",
        "contract_obligations",
        "validation_status IN ('PENDING_REVIEW', 'VALIDATED', 'REJECTED', 'NEEDS_CORRECTION')",
    )
    op.create_check_constraint(
        "ck_contract_obligations_source_attribution",
        "contract_obligations",
        "source_attribution IN ('EXPLICIT', 'INFERRED', 'UNRESOLVED')",
    )
    op.create_check_constraint(
        "ck_contract_obligations_confidence_range",
        "contract_obligations",
        "confidence_score IS NULL OR (confidence_score >= 0.0 AND confidence_score <= 1.0)",
    )
    op.create_check_constraint(
        "ck_contract_obligations_version_positive",
        "contract_obligations",
        "version >= 1",
    )


def downgrade() -> None:
    """Revert schema upgrade."""
    op.drop_constraint(
        "ck_contract_obligations_version_positive", "contract_obligations", type_="check"
    )
    op.drop_constraint(
        "ck_contract_obligations_confidence_range", "contract_obligations", type_="check"
    )
    op.drop_constraint(
        "ck_contract_obligations_source_attribution", "contract_obligations", type_="check"
    )
    op.drop_constraint(
        "ck_contract_obligations_validation_status", "contract_obligations", type_="check"
    )
    op.drop_constraint(
        "fk_contract_obligations_tenant_run", "contract_obligations", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_contract_obligations_tenant_page", "contract_obligations", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_contract_obligations_tenant_document", "contract_obligations", type_="foreignkey"
    )
    op.drop_index(op.f("ix_contract_obligations_is_active"), table_name="contract_obligations")
    op.drop_column("contract_obligations", "version")
    op.drop_column("contract_obligations", "is_active")

    op.drop_constraint(
        "ck_obligation_runs_status", "obligation_extraction_runs", type_="check"
    )
    op.drop_constraint(
        "fk_obligation_runs_tenant_document", "obligation_extraction_runs", type_="foreignkey"
    )
    op.drop_index(
        "uq_one_active_obligation_run_per_doc",
        table_name="obligation_extraction_runs",
        postgresql_where=sa.text("status = 'RUNNING'"),
    )
    op.drop_column("obligation_extraction_runs", "lease_expires_at")
    op.drop_column("obligation_extraction_runs", "lease_id")

    op.drop_constraint(
        "uq_obligation_runs_tenant_id_id", "obligation_extraction_runs", type_="unique"
    )
    op.drop_constraint("uq_document_pages_tenant_id_id", "document_pages", type_="unique")
    op.drop_constraint("uq_documents_tenant_id_id", "documents", type_="unique")
