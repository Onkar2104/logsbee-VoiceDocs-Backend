"""Add organization AI consent without changing existing records."""
from alembic import op
import sqlalchemy as sa

revision = "0040_organization_ai_policy"
down_revision = "0039_fallback_encryption"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("organization_ai_policies",
        sa.Column("account_id", sa.Uuid(), primary_key=True),
        sa.Column("external_ai_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM organization_ai_policies LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while organization AI consent records exist")
    op.drop_table("organization_ai_policies")
