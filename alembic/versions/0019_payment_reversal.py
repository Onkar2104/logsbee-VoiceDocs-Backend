"""Add auditable payment reversal fields."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0019_payment_reversal"
down_revision = "0018_payment_foundation"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("payment_transactions", sa.Column("reversed_at", sa.DateTime(timezone=True)))
    op.add_column("payment_transactions", sa.Column("reversed_by", UUID(as_uuid=True)))
    op.add_column("payment_transactions", sa.Column("reversal_reason", sa.Text()))
    op.create_check_constraint("ck_payment_reversal_complete", "payment_transactions", "(reversed_at IS NULL AND reversed_by IS NULL AND reversal_reason IS NULL) OR (reversed_at IS NOT NULL AND reversed_by IS NOT NULL AND reversal_reason IS NOT NULL)")

def downgrade():
    op.drop_constraint("ck_payment_reversal_complete", "payment_transactions", type_="check")
    for name in ("reversal_reason", "reversed_by", "reversed_at"):
        op.drop_column("payment_transactions", name)
