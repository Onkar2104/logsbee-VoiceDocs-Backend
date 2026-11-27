import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.client import utc_now


class LegalTemplate(Base):
    __tablename__ = "legal_templates"
    __table_args__ = (
        CheckConstraint("template_scope IN ('system', 'custom')", name="ck_template_scope"),
        CheckConstraint("(template_scope = 'system' AND account_id IS NULL) OR (template_scope = 'custom' AND account_id IS NOT NULL)", name="ck_template_owner"),
        CheckConstraint("template_kind IN ('primary', 'supporting')", name="ck_template_kind"),
        CheckConstraint("status IN ('draft', 'in_review', 'published', 'archived')", name="ck_template_status"),
        CheckConstraint("jurisdiction = 'IN'", name="ck_template_jurisdiction"),
        Index("uq_system_primary_template", "jurisdiction", "legal_category", "case_type", unique=True, postgresql_where=text("template_scope = 'system' AND template_kind = 'primary'")),
        Index("uq_system_template_key", "template_key", unique=True, postgresql_where=text("template_scope = 'system'")),
        UniqueConstraint("account_id", "template_key", name="uq_account_template_key"),
        Index("ix_template_account_scope_created", "account_id", "template_scope", "created_at", "id"),
        Index("ix_template_category_type_kind", "legal_category", "case_type", "template_kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    template_key: Mapped[str] = mapped_column(String(150), nullable=False)
    template_scope: Mapped[str] = mapped_column(String(20), nullable=False)
    template_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    jurisdiction: Mapped[str] = mapped_column(String(8), nullable=False, default="IN", server_default="IN")
    legal_category: Mapped[str] = mapped_column(String(100), nullable=False)
    case_type: Mapped[str] = mapped_column(String(100), nullable=False)
    document_type: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class LegalTemplateVersion(Base):
    __tablename__ = "legal_template_versions"
    __table_args__ = (
        UniqueConstraint("template_id", "language_code", "version_number", name="uq_template_language_version"),
        Index("ix_template_published_language_version", "template_id", "language_code", "version_number", postgresql_where=text("published_at IS NOT NULL")),
        CheckConstraint("published_at IS NULL OR (review_status = 'approved' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)", name="ck_template_version_publication"),
        CheckConstraint("version_number > 0", name="ck_template_version_positive"),
        CheckConstraint("review_status IN ('draft', 'pending_review', 'approved')", name="ck_template_review_status"),
        CheckConstraint("review_status != 'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)", name="ck_template_review_evidence"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("legal_templates.id", ondelete="RESTRICT"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    language_code: Mapped[str] = mapped_column(String(35), nullable=False)
    content_html: Mapped[str] = mapped_column(Text, nullable=False)
    field_schema: Mapped[dict] = mapped_column(JSONB, nullable=False)
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class CaseTemplateDetail(Base):
    __tablename__ = "case_template_details"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "client_id", "case_id"],
            ["client_cases.account_id", "client_cases.client_id", "client_cases.id"],
            name="fk_template_details_case_account", ondelete="RESTRICT",
        ),
        UniqueConstraint("case_id", "field_key", name="uq_case_template_field"),
        CheckConstraint("(value_json IS NOT NULL AND encrypted_value IS NULL) OR (value_json IS NULL AND encrypted_value IS NOT NULL)", name="ck_case_template_detail_value"),
        Index("ix_template_details_account_case", "account_id", "case_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    field_key: Mapped[str] = mapped_column(String(150), nullable=False)
    value_json: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    encrypted_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
