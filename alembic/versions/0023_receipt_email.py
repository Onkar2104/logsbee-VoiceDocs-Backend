from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision = "0023_receipt_email"
down_revision = "0022_payment_receipts"
branch_labels = None
depends_on = None

def upgrade():
    op.create_unique_constraint("uq_receipt_account_id","payment_receipts",["account_id","id"])
    op.create_table("receipt_email_attempts",
        sa.Column("id",UUID(as_uuid=True),primary_key=True),
        *[sa.Column(n,UUID(as_uuid=True),nullable=False) for n in ("account_id","receipt_id","actor_id","request_key")],
        sa.Column("recipient",sa.String(255),nullable=False),
        sa.Column("status",sa.String(20),nullable=False),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.ForeignKeyConstraint(["account_id","receipt_id"],["payment_receipts.account_id","payment_receipts.id"]),
        sa.UniqueConstraint("account_id","request_key"),
        sa.CheckConstraint("status IN ('pending','accepted','uncertain')"))
    op.create_index("ix_receipt_email_history","receipt_email_attempts",["account_id","receipt_id","created_at"])

def downgrade():
    op.drop_table("receipt_email_attempts")
    op.drop_constraint("uq_receipt_account_id","payment_receipts",type_="unique")
