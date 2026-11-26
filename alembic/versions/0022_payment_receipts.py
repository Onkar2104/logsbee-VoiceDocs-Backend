from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0022_payment_receipts"
down_revision = "0021_payment_adjustments"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("payment_receipts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        *[sa.Column(n, UUID(as_uuid=True), nullable=False) for n in ("account_id","client_id","transaction_id","issued_by")],
        sa.Column("receipt_number", sa.String(80), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id","client_id","transaction_id"], ["payment_transactions.account_id","payment_transactions.client_id","payment_transactions.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("account_id","transaction_id"),
        sa.UniqueConstraint("account_id","receipt_number"))

def downgrade():
    op.drop_table("payment_receipts")
