"""Persist retention notices without storing content."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0038_content_retention_notices"
down_revision = "0037_audio_transcript_storage"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("content_retention_notices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resource_type", sa.String(32), nullable=False),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("fallback_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("threshold", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "resource_type", "resource_id", "fallback_started_at", "threshold", name="uq_retention_notice_event"))
    op.create_index("ix_retention_notice_owner_created", "content_retention_notices", ["user_id", "created_at"])


def downgrade():
    op.drop_index("ix_retention_notice_owner_created", table_name="content_retention_notices")
    op.drop_table("content_retention_notices")
