"""Legal case template foundation."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0028_legal_case_templates"
down_revision = "0027_reminder_delivery"
branch_labels = None
depends_on = None

U = postgresql.UUID(as_uuid=True)
DT = sa.DateTime(timezone=True)


def upgrade():
    op.create_table(
        "legal_templates",
        sa.Column("id", U, primary_key=True),
        sa.Column("account_id", U),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("template_key", sa.String(150), nullable=False),
        sa.Column("template_scope", sa.String(20), nullable=False),
        sa.Column("template_kind", sa.String(20), nullable=False),
        sa.Column("jurisdiction", sa.String(8), nullable=False, server_default="IN"),
        sa.Column("legal_category", sa.String(100), nullable=False),
        sa.Column("case_type", sa.String(100), nullable=False),
        sa.Column("document_type", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("created_by", U),
        sa.Column("created_at", DT, nullable=False),
        sa.Column("updated_at", DT, nullable=False),
        sa.CheckConstraint("template_scope IN ('system', 'custom')", name="ck_template_scope"),
        sa.CheckConstraint("(template_scope = 'system' AND account_id IS NULL) OR (template_scope = 'custom' AND account_id IS NOT NULL)", name="ck_template_owner"),
        sa.CheckConstraint("template_kind IN ('primary', 'supporting')", name="ck_template_kind"),
        sa.CheckConstraint("status IN ('draft', 'in_review', 'published', 'archived')", name="ck_template_status"),
        sa.CheckConstraint("jurisdiction = 'IN'", name="ck_template_jurisdiction"),
        sa.UniqueConstraint("account_id", "template_key", name="uq_account_template_key"),
    )
    op.create_index("uq_system_primary_template", "legal_templates", ["jurisdiction", "legal_category", "case_type"], unique=True, postgresql_where=sa.text("template_scope = 'system' AND template_kind = 'primary'"))
    op.create_index("uq_system_template_key", "legal_templates", ["template_key"], unique=True, postgresql_where=sa.text("template_scope = 'system'"))
    op.create_table(
        "legal_template_versions",
        sa.Column("id", U, primary_key=True),
        sa.Column("template_id", U, sa.ForeignKey("legal_templates.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("language_code", sa.String(35), nullable=False),
        sa.Column("content_html", sa.Text(), nullable=False),
        sa.Column("field_schema", postgresql.JSONB(), nullable=False),
        sa.Column("review_status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("reviewed_by", U),
        sa.Column("reviewed_at", DT),
        sa.Column("review_notes", sa.Text()),
        sa.Column("created_at", DT, nullable=False),
        sa.UniqueConstraint("template_id", "language_code", "version_number", name="uq_template_language_version"),
        sa.CheckConstraint("version_number > 0", name="ck_template_version_positive"),
        sa.CheckConstraint("review_status IN ('draft', 'pending_review', 'approved')", name="ck_template_review_status"),
        sa.CheckConstraint("review_status != 'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)", name="ck_template_review_evidence"),
    )
    op.create_table(
        "case_template_details",
        sa.Column("id", U, primary_key=True),
        sa.Column("account_id", U, nullable=False),
        sa.Column("client_id", U, nullable=False),
        sa.Column("case_id", U, nullable=False),
        sa.Column("field_key", sa.String(150), nullable=False),
        sa.Column("value_json", postgresql.JSONB(none_as_null=True)),
        sa.Column("encrypted_value", sa.Text()),
        sa.Column("updated_by", U, nullable=False),
        sa.Column("created_at", DT, nullable=False),
        sa.Column("updated_at", DT, nullable=False),
        sa.ForeignKeyConstraint(["account_id", "client_id", "case_id"], ["client_cases.account_id", "client_cases.client_id", "client_cases.id"], name="fk_template_details_case_account", ondelete="RESTRICT"),
        sa.UniqueConstraint("case_id", "field_key", name="uq_case_template_field"),
        sa.CheckConstraint("(value_json IS NOT NULL AND encrypted_value IS NULL) OR (value_json IS NULL AND encrypted_value IS NOT NULL)", name="ck_case_template_detail_value"),
    )
    op.create_index("ix_template_details_account_case", "case_template_details", ["account_id", "case_id"])
    for column in (
        sa.Column("date_of_birth", sa.Date()),
        sa.Column("address", sa.Text()),
        sa.Column("occupation", sa.String(150)),
        sa.Column("aadhaar_encrypted", sa.Text()),
        sa.Column("aadhaar_last_four", sa.String(4)),
    ):
        op.add_column("clients", column)
    op.create_check_constraint("ck_clients_aadhaar_pair", "clients", "(aadhaar_encrypted IS NULL AND aadhaar_last_four IS NULL) OR (aadhaar_encrypted IS NOT NULL AND aadhaar_last_four IS NOT NULL AND aadhaar_last_four ~ '^[0-9]{4}$')")
    for column in (
        sa.Column("primary_template_version_id", U),
        sa.Column("template_completion_status", sa.String(20), nullable=False, server_default="not_applicable"),
        sa.Column("document_language", sa.String(35)),
        sa.Column("finalized_at", DT),
        sa.Column("finalized_by", U),
    ):
        op.add_column("client_cases", column)
    op.create_foreign_key("fk_cases_primary_template_version", "client_cases", "legal_template_versions", ["primary_template_version_id"], ["id"], ondelete="RESTRICT")
    op.create_check_constraint("ck_cases_template_completion", "client_cases", "template_completion_status IN ('not_applicable', 'draft', 'finalized')")
    op.create_check_constraint("ck_cases_template_finalized", "client_cases", "template_completion_status != 'finalized' OR (finalized_at IS NOT NULL AND finalized_by IS NOT NULL)")
    for column in (
        sa.Column("source_type", sa.String(20), nullable=False, server_default="regular"),
        sa.Column("template_version_id", U),
        sa.Column("template_values_snapshot", sa.Text()),
        sa.Column("template_review_status", sa.String(20)),
        sa.Column("document_language", sa.String(35)),
        sa.Column("is_primary_case_document", sa.Boolean(), nullable=False, server_default=sa.false()),
    ):
        op.add_column("documents", column)
    op.create_foreign_key("fk_documents_template_version", "documents", "legal_template_versions", ["template_version_id"], ["id"], ondelete="RESTRICT")
    op.create_check_constraint("ck_documents_source_type", "documents", "source_type IN ('regular', 'template', 'blank_case')")
    op.create_check_constraint("ck_documents_template_source", "documents", "(source_type = 'template') = (template_version_id IS NOT NULL)")
    op.create_check_constraint("ck_documents_template_case", "documents", "source_type = 'regular' OR case_id IS NOT NULL")
    op.create_check_constraint("ck_documents_primary_case", "documents", "NOT is_primary_case_document OR (case_id IS NOT NULL AND source_type = 'template')")
    op.create_index("uq_documents_primary_case", "documents", ["account_id", "case_id"], unique=True, postgresql_where=sa.text("is_primary_case_document AND NOT is_deleted"))


def downgrade():
    op.drop_index("uq_documents_primary_case", table_name="documents")
    for name in ("ck_documents_primary_case", "ck_documents_template_case", "ck_documents_template_source", "ck_documents_source_type"):
        op.drop_constraint(name, "documents", type_="check")
    op.drop_constraint("fk_documents_template_version", "documents", type_="foreignkey")
    for name in ("is_primary_case_document", "document_language", "template_review_status", "template_values_snapshot", "template_version_id", "source_type"):
        op.drop_column("documents", name)
    op.drop_constraint("ck_cases_template_finalized", "client_cases", type_="check")
    op.drop_constraint("ck_cases_template_completion", "client_cases", type_="check")
    op.drop_constraint("fk_cases_primary_template_version", "client_cases", type_="foreignkey")
    for name in ("finalized_by", "finalized_at", "document_language", "template_completion_status", "primary_template_version_id"):
        op.drop_column("client_cases", name)
    op.drop_constraint("ck_clients_aadhaar_pair", "clients", type_="check")
    for name in ("aadhaar_last_four", "aadhaar_encrypted", "occupation", "address", "date_of_birth"):
        op.drop_column("clients", name)
    op.drop_index("ix_template_details_account_case", table_name="case_template_details")
    op.drop_table("case_template_details")
    op.drop_table("legal_template_versions")
    op.drop_index("uq_system_template_key", table_name="legal_templates")
    op.drop_index("uq_system_primary_template", table_name="legal_templates")
    op.drop_table("legal_templates")
