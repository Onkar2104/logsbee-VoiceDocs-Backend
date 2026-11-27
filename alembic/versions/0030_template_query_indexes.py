"""Index template discovery and published version selection."""
from alembic import op
import sqlalchemy as sa

revision = "0030_template_query_indexes"
down_revision = "0029_template_publication"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_template_account_scope_created", "legal_templates",
                    ["account_id", "template_scope", "created_at", "id"])
    op.create_index("ix_template_category_type_kind", "legal_templates",
                    ["legal_category", "case_type", "template_kind"])
    op.create_index("ix_template_published_language_version", "legal_template_versions",
                    ["template_id", "language_code", "version_number"],
                    postgresql_where=sa.text("published_at IS NOT NULL"))


def downgrade():
    op.drop_index("ix_template_published_language_version", table_name="legal_template_versions")
    op.drop_index("ix_template_category_type_kind", table_name="legal_templates")
    op.drop_index("ix_template_account_scope_created", table_name="legal_templates")
