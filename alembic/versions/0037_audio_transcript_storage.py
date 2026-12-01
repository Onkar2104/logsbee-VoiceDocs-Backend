"""Track transcript storage independently of audio bytes."""
from alembic import op
import sqlalchemy as sa

revision = "0037_audio_transcript_storage"
down_revision = "0036_content_retention"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("audio_recordings", sa.Column("transcript_drive_file_id", sa.String(255), nullable=True))
    op.add_column("audio_recordings", sa.Column("transcript_sha256", sa.String(64), nullable=True))
    op.add_column("audio_recordings", sa.Column("transcript_fallback_created_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("audio_recordings", sa.Column("transcript_expired_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(sa.text(
        "UPDATE audio_recordings SET transcript_fallback_created_at = CURRENT_TIMESTAMP "
        "WHERE transcript IS NOT NULL AND transcript_fallback_created_at IS NULL"))
    op.create_index("ix_audio_transcript_fallback", "audio_recordings", ["transcript_fallback_created_at"])


def downgrade():
    # Downgrade requires restoring external transcripts first.
    connection = op.get_bind()
    if connection.execute(sa.text(
        "SELECT count(*) FROM audio_recordings WHERE transcript_drive_file_id IS NOT NULL "
        "AND transcript IS NULL")).scalar():
        raise RuntimeError("Restore external audio transcripts before downgrading.")
    op.drop_index("ix_audio_transcript_fallback", table_name="audio_recordings")
    for column in ("transcript_expired_at", "transcript_fallback_created_at",
                   "transcript_sha256", "transcript_drive_file_id"):
        op.drop_column("audio_recordings", column)
