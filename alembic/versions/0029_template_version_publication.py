"""Require explicit version publication.

Revision ID: 0029_template_publication
Revises: 0028_legal_case_templates
"""
from alembic import op
import sqlalchemy as sa

revision = "0029_template_publication"
down_revision = "0028_legal_case_templates"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("legal_template_versions", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
    # Do not infer publication from approval. Preserve versions already pinned
    # by existing cases or documents, which were usable under the old policy.
    op.execute("""
        UPDATE legal_template_versions v SET published_at = v.reviewed_at
        WHERE v.review_status = 'approved' AND v.reviewed_by IS NOT NULL
          AND v.reviewed_at IS NOT NULL AND (
            EXISTS (SELECT 1 FROM client_cases c WHERE c.primary_template_version_id = v.id)
            OR EXISTS (SELECT 1 FROM documents d WHERE d.template_version_id = v.id)
          )
    """)
    op.create_check_constraint("ck_template_version_publication", "legal_template_versions",
        "published_at IS NULL OR (review_status = 'approved' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)")


def downgrade():
    op.drop_constraint("ck_template_version_publication", "legal_template_versions", type_="check")
    op.drop_column("legal_template_versions", "published_at")
