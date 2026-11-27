from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0020_payment_credit"
down_revision = "0019_payment_reversal"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("payment_credit_events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        *[sa.Column(name, UUID(as_uuid=True), nullable=False) for name in ("account_id","client_id","transaction_id","actor_id")],
        sa.Column("request_key", sa.String(100), nullable=False),
        sa.Column("amount", sa.Numeric(14,2), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id","client_id","transaction_id"], ["payment_transactions.account_id","payment_transactions.client_id","payment_transactions.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("account_id","request_key"),
        sa.CheckConstraint("amount > 0"))

def downgrade():
    op.drop_table("payment_credit_events")
