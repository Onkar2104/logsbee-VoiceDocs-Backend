from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision = "0024_payment_notifications"
down_revision = "0023_receipt_email"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("payment_notifications",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("event_key", sa.String(160), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("account_id","user_id","event_key"))
    op.create_index("ix_payment_notification_inbox","payment_notifications",["account_id","user_id","created_at"])

def downgrade():
    op.drop_table("payment_notifications")
