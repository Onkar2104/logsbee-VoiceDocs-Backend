"""Add metadata-only workspace security activity."""
from alembic import op
import sqlalchemy as sa

revision = "0042_workspace_security_events"
down_revision = "0041_document_share_export"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("workspace_security_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False))
    op.create_index("ix_workspace_security_account_created", "workspace_security_events", ["account_id", "created_at"])
    op.create_index("ix_workspace_security_created", "workspace_security_events", ["created_at"])

def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM workspace_security_events LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while security activity exists")
    op.drop_table("workspace_security_events")
