"""Add encrypted fallback content sidecars without modifying existing data."""
from alembic import op
import sqlalchemy as sa

revision = "0039_fallback_encryption"
down_revision = "0038_content_retention_notices"
branch_labels = None
depends_on = None

FIELDS = {
    "documents": ("content", "template_values_snapshot"),
    "document_format_versions": ("content_json", "content_html", "legal_metadata"),
    "audio_recordings": ("file_data", "transcript"),
    "legal_template_versions": ("content_html", "original_content_html", "formatted_content_html"),
}


def upgrade():
    for table, fields in FIELDS.items():
        for field in fields:
            op.add_column(table, sa.Column(field + "_encrypted", sa.Text(), nullable=True))


def downgrade():
    # Dropping sidecars after encrypted writes could destroy the sole copy.
    connection = op.get_bind()
    for table, fields in FIELDS.items():
        for field in fields:
            column = field + "_encrypted"
            if connection.execute(sa.text(
                f"SELECT 1 FROM {table} WHERE {column} IS NOT NULL LIMIT 1"
            )).first():
                raise RuntimeError("Cannot downgrade while encrypted fallback content exists")
    for table, fields in reversed(tuple(FIELDS.items())):
        for field in reversed(fields):
            op.drop_column(table, field + "_encrypted")
