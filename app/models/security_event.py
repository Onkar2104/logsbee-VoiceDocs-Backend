"""Metadata-only security activity, scoped to an organization."""
from datetime import datetime, timezone
from uuid import UUID, uuid4
from sqlalchemy import Boolean, false, DateTime, Index, String, JSON
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid
from app.db.base import Base

class SecurityEvent(Base):
    __tablename__ = "workspace_security_events"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    notification_processed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    __table_args__ = (Index("ix_workspace_security_account_created", "account_id", "created_at"), Index("ix_workspace_security_created", "created_at"))
