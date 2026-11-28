"""Add workspace content and independent custom activation evidence."""
from alembic import op
import sqlalchemy as sa

revision = "0031_template_workspace"
down_revision = "0030_template_query_indexes"
branch_labels = None
depends_on = None

TABLE = "legal_template_versions"
CHECKS = {
    "ck_template_analysis_status": "analysis_status IN ('pending', 'completed', 'failed')",
    "ck_template_content_variant": "active_content_variant IN ('original', 'formatted')",
    "ck_template_formatted_present": "active_content_variant != 'formatted' OR formatted_content_html IS NOT NULL",
    "ck_template_activation_evidence": "activated_at IS NULL OR (analysis_status = 'completed' AND analysis_content_hash IS NOT NULL AND analyzed_at IS NOT NULL AND original_content_html IS NOT NULL)",
}

def upgrade():
    op.add_column(TABLE, sa.Column("original_content_html", sa.Text(), nullable=True))
    op.add_column(TABLE, sa.Column("formatted_content_html", sa.Text(), nullable=True))
    op.add_column(TABLE, sa.Column("analysis_status", sa.String(20), nullable=False, server_default="pending"))
    op.add_column(TABLE, sa.Column("analysis_content_hash", sa.String(64), nullable=True))
    op.add_column(TABLE, sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(TABLE, sa.Column("active_content_variant", sa.String(20), nullable=False, server_default="original"))
    op.add_column(TABLE, sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True))
    for name, expression in CHECKS.items():
        op.create_check_constraint(name, TABLE, expression)

def downgrade():
    for name in reversed(list(CHECKS)):
        op.drop_constraint(name, TABLE, type_="check")
    for column in ("activated_at", "active_content_variant", "analyzed_at", "analysis_content_hash", "analysis_status", "formatted_content_html", "original_content_html"):
        op.drop_column(TABLE, column)
