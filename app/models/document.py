import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint, text, false
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        ForeignKeyConstraint(["account_id", "client_id"], ["clients.account_id", "clients.id"], name="fk_documents_client_account", ondelete="RESTRICT"),
        ForeignKeyConstraint(["account_id", "client_id", "case_id"], ["client_cases.account_id", "client_cases.client_id", "client_cases.id"], name="fk_documents_case_client_account", ondelete="RESTRICT"),
        CheckConstraint("case_id IS NULL OR client_id IS NOT NULL", name="ck_documents_case_requires_client"),
        Index("ix_documents_fallback_age", "fallback_created_at"),
        Index("ix_documents_account_client", "account_id", "client_id"),
        Index("ix_documents_account_case", "account_id", "case_id"),
        CheckConstraint("source_type IN ('regular', 'template', 'blank_case')", name="ck_documents_source_type"),
        CheckConstraint("(source_type = 'template') = (template_version_id IS NOT NULL)", name="ck_documents_template_source"),
        CheckConstraint("source_type = 'regular' OR case_id IS NOT NULL", name="ck_documents_template_case"),
        CheckConstraint("NOT is_primary_case_document OR (case_id IS NOT NULL AND source_type = 'template')", name="ck_documents_primary_case"),
        Index("uq_documents_primary_case", "account_id", "case_id", unique=True, postgresql_where=text("is_primary_case_document AND NOT is_deleted")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, default="regular", server_default="regular")
    template_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("legal_template_versions.id", ondelete="RESTRICT"), nullable=True)
    template_values_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    template_values_snapshot_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    template_review_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    document_language: Mapped[str | None] = mapped_column(String(35), nullable=True)
    is_primary_case_document: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    formatting_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="general")
    jurisdiction: Mapped[str | None] = mapped_column(String(8), nullable=True)
    legal_category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    document_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Retained during the transition to Drive-backed content so existing documents remain usable.
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    client_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    canonical_drive_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    canonical_content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fallback_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=utc_now)
    content_expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    drive_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True, unique=True)
    drive_web_view_link: Mapped[str | None] = mapped_column(Text, nullable=True)
    backup_status: Mapped[str] = mapped_column(String(20), nullable=False, default="not_backed_up")
    last_backup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    shares: Mapped[list["DocumentShare"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    format_versions: Mapped[list["DocumentFormatVersion"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", foreign_keys="DocumentFormatVersion.document_id"
    )
    active_format_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_format_versions.id", ondelete="SET NULL", use_alter=True), nullable=True
    )
    active_format_version: Mapped["DocumentFormatVersion | None"] = relationship(
        foreign_keys=[active_format_version_id], post_update=True
    )


class DocumentShare(Base):
    __tablename__ = "document_shares"
    __table_args__ = (UniqueConstraint("document_id", "shared_with_user_id", name="uq_document_share_user"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    shared_with_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    shared_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    can_export: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    edit_request_status: Mapped[str] = mapped_column(String(20), nullable=False, default="none")
    edit_approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    edit_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    document: Mapped[Document] = relationship(back_populates="shares")
