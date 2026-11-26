"""Add encrypted supporting files without modifying existing records."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision = "0013_client_files"
down_revision = "0012_client_management"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("client_files",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        *[sa.Column(n, UUID(as_uuid=True), nullable=n == "case_id") for n in ("account_id", "client_id", "case_id", "uploaded_by")],
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("file_size", sa.Integer, nullable=False),
        sa.Column("encrypted_data", sa.LargeBinary, nullable=False),
        sa.Column("drive_file_id", sa.String(255)),
        sa.Column("is_archived", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id", "client_id"], ["clients.account_id", "clients.id"]),
        sa.ForeignKeyConstraint(["account_id", "client_id", "case_id"], ["client_cases.account_id", "client_cases.client_id", "client_cases.id"]))
    op.create_index("ix_client_files_scope", "client_files", ["account_id", "client_id", "is_archived", "created_at"])

def downgrade():
    op.drop_table("client_files")
