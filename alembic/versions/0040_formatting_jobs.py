"""Add durable formatting job metadata without copying confidential content."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0040_formatting_jobs"
down_revision = "0039_template_search_trigram"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "formatting_jobs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("requested_by", UUID(as_uuid=True), nullable=False),
        sa.Column("resource_kind", sa.String(16), nullable=False),
        sa.Column("resource_id", UUID(as_uuid=True), nullable=False),
        sa.Column("source_version_id", UUID(as_uuid=True)),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("result_version_id", UUID(as_uuid=True)),
        sa.Column("error_code", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("resource_kind IN ('document', 'template')", name="ck_format_job_kind"),
        sa.CheckConstraint("status IN ('queued', 'processing', 'saving', 'completed', 'failed')", name="ck_format_job_status"),
    )
    op.create_index("ix_format_jobs_requester", "formatting_jobs", ["account_id", "requested_by", "created_at"])
    op.create_index("ix_format_jobs_queue", "formatting_jobs", ["status", "created_at"])

def downgrade():
    op.drop_table("formatting_jobs")
