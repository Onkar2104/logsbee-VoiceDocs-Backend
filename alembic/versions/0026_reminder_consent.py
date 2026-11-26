from alembic import op
import sqlalchemy as sa
revision = "0026_reminder_consent"
down_revision = "0025_reminder_settings"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("reminder_consents",
        sa.Column("id",sa.Uuid(),primary_key=True),
        *[sa.Column(n,sa.Uuid(),nullable=False) for n in ("account_id","client_id","actor_id")],
        sa.Column("channel",sa.String(12),nullable=False),
        sa.Column("granted",sa.Boolean(),nullable=False),
        sa.Column("recipient",sa.String(255)),
        sa.Column("evidence",sa.String(1000),nullable=False),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.ForeignKeyConstraint(["account_id","client_id"],["clients.account_id","clients.id"],ondelete="RESTRICT"),
        sa.CheckConstraint("channel IN ('email','whatsapp')"))
    op.create_index("ix_reminder_consent_latest","reminder_consents",["account_id","client_id","channel","created_at"])

def downgrade():
    op.drop_table("reminder_consents")
