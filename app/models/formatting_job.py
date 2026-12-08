"""Durable formatting job metadata; never stores document text or credentials."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import DateTime, String, Index, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base

class FormattingJob(Base):
    __tablename__ = "formatting_jobs"
    __table_args__ = (
        CheckConstraint("resource_kind IN ('document', 'template')", name="ck_format_job_kind"),
        CheckConstraint("status IN ('queued', 'processing', 'saving', 'completed', 'failed')", name="ck_format_job_status"),
        Index("ix_format_jobs_requester", "account_id", "requested_by", "created_at"),
        Index("ix_format_jobs_queue", "status", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    requested_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    resource_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    result_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
