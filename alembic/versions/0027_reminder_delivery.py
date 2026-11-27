from alembic import op
import sqlalchemy as sa
revision = "0027_reminder_delivery"
down_revision = "0026_reminder_consent"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("reminder_deliveries",
        sa.Column("id",sa.Uuid(),primary_key=True),
        sa.Column("account_id",sa.Uuid(),nullable=False),
        sa.Column("client_id",sa.Uuid(),nullable=False),
        sa.Column("event_key",sa.String(180),nullable=False),
        sa.Column("recipient",sa.String(255),nullable=False),
        sa.Column("status",sa.String(20),nullable=False),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint("account_id","event_key"),
        sa.ForeignKeyConstraint(["account_id","client_id"],["clients.account_id","clients.id"]),
        sa.CheckConstraint("status IN ('pending','accepted','uncertain','cancelled')"))

def downgrade():
    op.drop_table("reminder_deliveries")
