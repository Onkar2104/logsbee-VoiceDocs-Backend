"""Index client search fields using PostgreSQL trigrams."""
from alembic import op

revision = "0033_client_search_indexes"
down_revision = "0032_template_activation"
branch_labels = None
depends_on = None

FIELDS = {
    "first_name": "first_name",
    "last_name": "last_name",
    "full_name": "(first_name || ' ' || last_name)",
    "phone_number": "phone_number",
    "email": "email",
}

def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    for name, expression in FIELDS.items():
        op.execute(f"CREATE INDEX ix_clients_trgm_{name} ON clients USING gin ({expression} gin_trgm_ops)")

def downgrade():
    for name in FIELDS:
        op.execute(f"DROP INDEX ix_clients_trgm_{name}")
    # Keep the extension: other database objects may depend on it.
