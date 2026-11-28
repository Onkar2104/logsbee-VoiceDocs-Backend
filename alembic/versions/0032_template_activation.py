"""Allow saved workspace activation independently of field analysis."""
from alembic import op

revision = "0032_template_activation"
down_revision = "0031_template_workspace"
branch_labels = None
depends_on = None

TABLE = "legal_template_versions"
NAME = "ck_template_activation_evidence"
OLD = "activated_at IS NULL OR (analysis_status = 'completed' AND analysis_content_hash IS NOT NULL AND analyzed_at IS NOT NULL AND original_content_html IS NOT NULL)"
NEW = "activated_at IS NULL OR original_content_html IS NOT NULL"


def upgrade():
    op.drop_constraint(NAME, TABLE, type_="check")
    op.create_check_constraint(NAME, TABLE, NEW)


def downgrade():
    # Refuse downgrade if newly activated, unanalyzed versions exist.
    # PostgreSQL validates the old constraint; no existing data is deleted.
    op.drop_constraint(NAME, TABLE, type_="check")
    op.create_check_constraint(NAME, TABLE, OLD)
