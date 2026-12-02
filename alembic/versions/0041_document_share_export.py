"""Add explicit per-share export permission; preserve existing shares."""
from alembic import op
import sqlalchemy as sa

revision = "0041_document_share_export"
down_revision = "0040_organization_ai_policy"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("document_shares", sa.Column("can_export", sa.Boolean(),
                                               nullable=False, server_default=sa.false()))


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM document_shares WHERE can_export LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while explicit export grants exist")
    op.drop_column("document_shares", "can_export")
