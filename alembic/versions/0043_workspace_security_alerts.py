"""Add security notification delivery ledger."""
from alembic import op
import sqlalchemy as sa
revision = "0043_workspace_security_alerts"
down_revision = "0042_workspace_security_events"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("workspace_security_events", sa.Column("notification_processed", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.alter_column("workspace_security_events", "notification_processed", server_default=sa.false())
    op.create_table("workspace_security_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("event_id", sa.Uuid(), sa.ForeignKey("workspace_security_events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(100), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("event_id", "user_id", name="uq_workspace_security_delivery_recipient"))
    op.create_index("ix_workspace_security_delivery_cooldown", "workspace_security_deliveries", ["account_id", "user_id", "kind", "created_at"])

def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM workspace_security_deliveries LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while security deliveries exist")
    op.drop_table("workspace_security_deliveries")
    op.drop_column("workspace_security_events", "notification_processed")
