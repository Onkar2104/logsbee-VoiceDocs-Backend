"""Add organization-scoped clients, assignments and cases.

Revision ID: 0012_client_management
Revises: 0011_user_jurisdiction_country
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0012_client_management"
down_revision = "0011_user_jurisdiction_country"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "clients",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("phone_number", sa.String(20), nullable=False),
        sa.Column("created_by", UUID(as_uuid=True), nullable=False),
        sa.Column("updated_by", UUID(as_uuid=True), nullable=True),
        sa.Column("is_archived", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("account_id", "id", name="uq_clients_account_id"),
        sa.UniqueConstraint("account_id", "phone_number", name="uq_clients_account_phone"),
    )
    op.create_index("ix_clients_account_archive_created", "clients", ["account_id","is_archived","created_at"])
    op.create_table(
        "client_assignments",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("client_id", UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_by", UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id", "client_id"], ["clients.account_id", "clients.id"], name="fk_assignments_client_account", ondelete="RESTRICT"),
        sa.UniqueConstraint("client_id", "user_id", name="uq_client_assignment_user"),
    )
    op.create_index("ix_assignments_account_user", "client_assignments", ["account_id","user_id"])
    op.create_table(
        "client_cases",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("client_id", UUID(as_uuid=True), nullable=False),
        sa.Column("case_title", sa.String(255), nullable=False),
        sa.Column("case_number", sa.String(100), nullable=True),
        sa.Column("case_type", sa.String(100), nullable=False),
        sa.Column("court_name", sa.String(255), nullable=True),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("filing_date", sa.Date, nullable=True),
        sa.Column("next_hearing_date", sa.Date, nullable=True),
        sa.Column("created_by", UUID(as_uuid=True), nullable=False),
        sa.Column("updated_by", UUID(as_uuid=True), nullable=True),
        sa.Column("is_archived", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id", "client_id"], ["clients.account_id", "clients.id"], name="fk_cases_client_account", ondelete="RESTRICT"),
        sa.UniqueConstraint("account_id", "client_id", "id", name="uq_cases_account_client_id"),
        sa.CheckConstraint("status IN ('pending', 'active', 'on_hold', 'closed')", name="ck_cases_status"),
    )
    op.create_index("ix_cases_account_client_archive", "client_cases", ["account_id","client_id","is_archived"])
    op.add_column("documents", sa.Column("client_id", UUID(as_uuid=True), nullable=True))
    op.add_column("documents", sa.Column("case_id", UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_documents_client_account", "documents", "clients", ["account_id", "client_id"], ["account_id", "id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_documents_case_client_account", "documents", "client_cases", ["account_id", "client_id", "case_id"], ["account_id", "client_id", "id"], ondelete="RESTRICT")
    op.create_check_constraint("ck_documents_case_requires_client", "documents", "case_id IS NULL OR client_id IS NOT NULL")
    op.create_index("ix_documents_account_client", "documents", ["account_id", "client_id"])
    op.create_index("ix_documents_account_case", "documents", ["account_id", "case_id"])


def downgrade() -> None:
    op.drop_index("ix_documents_account_case", table_name="documents")
    op.drop_index("ix_documents_account_client", table_name="documents")
    op.drop_constraint("ck_documents_case_requires_client", "documents", type_="check")
    op.drop_constraint("fk_documents_case_client_account", "documents", type_="foreignkey")
    op.drop_constraint("fk_documents_client_account", "documents", type_="foreignkey")
    op.drop_column("documents", "case_id")
    op.drop_column("documents", "client_id")
    op.drop_table("client_cases")
    op.drop_table("client_assignments")
    op.drop_table("clients")
