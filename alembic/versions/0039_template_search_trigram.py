"""Add PostgreSQL trigram indexes for authorized template search."""
from alembic import op

revision = "0039_template_search_trigram"
down_revision = "0038_content_retention_notices"
branch_labels = None
depends_on = None

INDEXES = {
    "ix_templates_name_trgm": "name",
    "ix_templates_category_trgm": "legal_category",
    "ix_templates_case_type_trgm": "case_type",
}

def upgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    for name, column in INDEXES.items():
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON legal_templates USING gin ({column} gin_trgm_ops)")

def downgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for name in INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {name}")
