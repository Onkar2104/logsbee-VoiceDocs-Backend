"""Add canonical Drive content references without removing existing content."""
from alembic import op
import sqlalchemy as sa

revision = "0034_drive_content_refs"
down_revision = "0033_client_search_indexes"
branch_labels = None
depends_on = None

TABLES = ("documents", "document_format_versions")

def upgrade():
    for table in TABLES:
        op.add_column(table, sa.Column("canonical_drive_file_id", sa.String(255), nullable=True))
        op.add_column(table, sa.Column("canonical_content_sha256", sa.String(64), nullable=True))
        op.add_column(table, sa.Column("fallback_created_at", sa.DateTime(timezone=True), nullable=True))

def downgrade():
    for table in TABLES:
        for column in ("fallback_created_at", "canonical_content_sha256", "canonical_drive_file_id"):
            op.drop_column(table, column)
