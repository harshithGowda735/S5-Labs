"""add_phase4_policies_and_policy_versions

Revision ID: 06e7600e96ed
Revises: 0d9ac18e9c40
Create Date: 2026-12-05 23:26:20.987742

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "06e7600e96ed"
down_revision: str | Sequence[str] | None = "0d9ac18e9c40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply schema upgrade."""
    op.create_unique_constraint(
        "uq_contract_obligations_tenant_id_id", "contract_obligations", ["tenant_id", "id"]
    )
    op.create_table(
        "policies",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=True),
        sa.Column("policy_type", sa.String(length=64), nullable=False),
        sa.Column("policy_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("active_version_id", sa.Uuid(), nullable=True),
        sa.Column("latest_version_num", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'PENDING_APPROVAL', 'APPROVED', 'ACTIVE', 'INACTIVE')",
            name=op.f("ck_policies_ck_policies_status"),
        ),
        sa.CheckConstraint(
            "latest_version_num >= 1", name=op.f("ck_policies_ck_policies_latest_version_positive")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            name="fk_policies_tenant_vendor",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_policies_tenant_id_tenants"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["vendor_id"], ["vendors.id"], name=op.f("fk_policies_vendor_id_vendors"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policies")),
        sa.UniqueConstraint("tenant_id", "id", name="uq_policies_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "policy_key", name="uq_policies_tenant_policy_key"),
    )
    op.create_index(op.f("ix_policies_policy_type"), "policies", ["policy_type"], unique=False)
    op.create_index(op.f("ix_policies_tenant_id"), "policies", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_policies_vendor_id"), "policies", ["vendor_id"], unique=False)
    op.create_table(
        "policy_versions",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("version_num", sa.Integer(), nullable=False),
        sa.Column("source_obligation_id", sa.Uuid(), nullable=False),
        sa.Column("source_document_id", sa.Uuid(), nullable=False),
        sa.Column("source_page_number", sa.Integer(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=True),
        sa.Column("policy_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column(
            "parameters_json",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_until", sa.Date(), nullable=True),
        sa.Column(
            "compilation_metadata",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("compiled_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("compiled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deactivated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'PENDING_APPROVAL', 'APPROVED', 'ACTIVE', "
            "'SUPERSEDED', 'REJECTED', 'INACTIVE')",
            name=op.f("ck_policy_versions_ck_policy_versions_status"),
        ),
        sa.CheckConstraint(
            "version_num >= 1", name=op.f("ck_policy_versions_ck_policy_versions_version_positive")
        ),
        sa.ForeignKeyConstraint(
            ["activated_by_user_id"],
            ["users.id"],
            name=op.f("fk_policy_versions_activated_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_user_id"],
            ["users.id"],
            name=op.f("fk_policy_versions_approved_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["compiled_by_user_id"],
            ["users.id"],
            name=op.f("fk_policy_versions_compiled_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["deactivated_by_user_id"],
            ["users.id"],
            name=op.f("fk_policy_versions_deactivated_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["policy_id"],
            ["policies.id"],
            name=op.f("fk_policy_versions_policy_id_policies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_document_id"],
            ["documents.id"],
            name=op.f("fk_policy_versions_source_document_id_documents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_obligation_id"],
            ["contract_obligations.id"],
            name=op.f("fk_policy_versions_source_obligation_id_contract_obligations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "policy_id"],
            ["policies.tenant_id", "policies.id"],
            name="fk_policy_versions_tenant_policy",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_document_id"],
            ["documents.tenant_id", "documents.id"],
            name="fk_policy_versions_tenant_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_obligation_id"],
            ["contract_obligations.tenant_id", "contract_obligations.id"],
            name="fk_policy_versions_tenant_obligation",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            name="fk_policy_versions_tenant_vendor",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_policy_versions_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["vendor_id"],
            ["vendors.id"],
            name=op.f("fk_policy_versions_vendor_id_vendors"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policy_versions")),
        sa.UniqueConstraint("policy_id", "version_num", name="uq_policy_versions_policy_version"),
    )
    op.create_index(
        op.f("ix_policy_versions_policy_id"), "policy_versions", ["policy_id"], unique=False
    )
    op.create_index(
        op.f("ix_policy_versions_source_document_id"),
        "policy_versions",
        ["source_document_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_policy_versions_source_obligation_id"),
        "policy_versions",
        ["source_obligation_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_policy_versions_status"), "policy_versions", ["status"], unique=False
    )
    op.create_index(
        op.f("ix_policy_versions_tenant_id"), "policy_versions", ["tenant_id"], unique=False
    )
    op.create_index(
        op.f("ix_policy_versions_vendor_id"), "policy_versions", ["vendor_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_policies_active_version_id_policy_versions"),
        "policies",
        "policy_versions",
        ["active_version_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Revert schema upgrade."""
    op.drop_constraint(
        op.f("fk_policies_active_version_id_policy_versions"), "policies", type_="foreignkey"
    )
    op.drop_index(op.f("ix_policy_versions_vendor_id"), table_name="policy_versions")
    op.drop_index(op.f("ix_policy_versions_tenant_id"), table_name="policy_versions")
    op.drop_index(op.f("ix_policy_versions_status"), table_name="policy_versions")
    op.drop_index(op.f("ix_policy_versions_source_obligation_id"), table_name="policy_versions")
    op.drop_index(op.f("ix_policy_versions_source_document_id"), table_name="policy_versions")
    op.drop_index(op.f("ix_policy_versions_policy_id"), table_name="policy_versions")
    op.drop_table("policy_versions")
    op.drop_index(op.f("ix_policies_vendor_id"), table_name="policies")
    op.drop_index(op.f("ix_policies_tenant_id"), table_name="policies")
    op.drop_index(op.f("ix_policies_policy_type"), table_name="policies")
    op.drop_table("policies")
    op.drop_constraint(
        "uq_contract_obligations_tenant_id_id", "contract_obligations", type_="unique"
    )
