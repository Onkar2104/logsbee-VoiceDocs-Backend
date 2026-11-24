from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision = "0016_employee_audit"
down_revision = "0015_case_legal_category"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("voicedocs_employee_audit",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("actor_id", UUID(as_uuid=True), nullable=False),
        sa.Column("employee_id", UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_employee_audit_account_time", "voicedocs_employee_audit", ["account_id", "created_at"])

def downgrade():
    op.drop_table("voicedocs_employee_audit")
