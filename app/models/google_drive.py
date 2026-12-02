import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, Text, Float, UniqueConstraint, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class GoogleDriveConnection(Base):
    __tablename__ = "google_drive_connections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, unique=True, index=True)
    google_email: Mapped[str] = mapped_column(String(320), nullable=False)
    encrypted_refresh_token: Mapped[str] = mapped_column(Text, nullable=False)
    recordings_folder_id: Mapped[str] = mapped_column(String(255), nullable=False)
    documents_folder_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    auto_backup_documents: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class GoogleOAuthState(Base):
    __tablename__ = "google_oauth_states"

    state: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AudioRecording(Base):
    __tablename__ = "audio_recordings"
    __table_args__ = (
        Index("ix_audio_recordings_fallback_age", "fallback_created_at"),
        Index("ix_audio_transcript_fallback", "transcript_fallback_created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True)
    drive_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True, index=True)
    file_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    file_data_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    fallback_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=utc_now)
    content_expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    backup_status: Mapped[str] = mapped_column(String(20), nullable=False, default="not_backed_up")
    last_backup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    language: Mapped[str | None] = mapped_column(String(20), nullable=True)
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript_drive_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    transcript_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    transcript_fallback_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    transcript_expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class ContentRetentionNotice(Base):
    __tablename__ = "content_retention_notices"
    __table_args__ = (
        UniqueConstraint("user_id", "resource_type", "resource_id", "fallback_started_at", "threshold", name="uq_retention_notice_event"),
        Index("ix_retention_notice_owner_created", "user_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    fallback_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    threshold: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
