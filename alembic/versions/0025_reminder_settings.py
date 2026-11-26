from alembic import op
import sqlalchemy as sa

revision = "0025_reminder_settings"
down_revision = "0024_payment_notifications"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("payment_reminder_settings",
        sa.Column("account_id",sa.Uuid(),primary_key=True),
        *[sa.Column(n,sa.Boolean(),nullable=False) for n in ("dashboard_enabled","email_enabled","whatsapp_enabled")],
        sa.Column("day_offsets",sa.JSON(),nullable=False),
        sa.Column("send_time",sa.String(5),nullable=False),
        sa.Column("updated_by",sa.Uuid(),nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True),nullable=False))

def downgrade():
    op.drop_table("payment_reminder_settings")
