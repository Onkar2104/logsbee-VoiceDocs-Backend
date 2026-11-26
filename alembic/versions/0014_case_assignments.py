"""Independent case assignments."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision = "0014_case_assignments"
down_revision = "0013_client_files"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("case_assignments",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        *[sa.Column(n, UUID(as_uuid=True), nullable=False) for n in ("account_id", "client_id", "case_id", "user_id", "assigned_by")],
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id", "client_id", "case_id"], ["client_cases.account_id", "client_cases.client_id", "client_cases.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("case_id", "user_id", name="uq_case_assignment_user"))
    op.create_index("ix_case_assignments_account_user", "case_assignments", ["account_id", "user_id"])

def downgrade():
    op.drop_table("case_assignments")
