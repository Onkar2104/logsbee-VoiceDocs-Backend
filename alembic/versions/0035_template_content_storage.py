"""Add external template content references."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0035_template_content_storage"
down_revision = "0034_drive_content_refs"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("legal_template_versions", sa.Column("repository_content_path", sa.String(512), nullable=True))
    op.add_column("legal_template_versions", sa.Column("canonical_drive_file_id", sa.String(255), nullable=True))
    op.add_column("legal_template_versions", sa.Column("canonical_content_sha256", sa.String(64), nullable=True))
    op.add_column("legal_template_versions", sa.Column("storage_owner_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("legal_template_versions", sa.Column("fallback_created_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    for column in ("fallback_created_at", "storage_owner_user_id", "canonical_content_sha256", "canonical_drive_file_id", "repository_content_path"):
        op.drop_column("legal_template_versions", column)
