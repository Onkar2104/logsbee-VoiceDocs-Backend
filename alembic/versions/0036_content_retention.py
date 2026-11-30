"""Add content expiry metadata; existing content receives a fresh grace period."""
from alembic import op
import sqlalchemy as sa

revision = "0036_content_retention"
down_revision = "0035_template_content_storage"
branch_labels = None
depends_on = None

TABLES = ("documents", "document_format_versions", "legal_template_versions", "audio_recordings")


def upgrade():
    op.add_column("audio_recordings", sa.Column("fallback_created_at", sa.DateTime(timezone=True), nullable=True))
    for table in TABLES:
        op.add_column(table, sa.Column("content_expired_at", sa.DateTime(timezone=True), nullable=True))
        op.execute(sa.text(f"UPDATE {table} SET fallback_created_at = CURRENT_TIMESTAMP WHERE fallback_created_at IS NULL"))
        op.create_index(f"ix_{table}_fallback_age", table, ["fallback_created_at"])


def downgrade():
    for table in reversed(TABLES):
        op.drop_index(f"ix_{table}_fallback_age", table_name=table)
        op.drop_column(table, "content_expired_at")
    op.drop_column("audio_recordings", "fallback_created_at")
