"""Organization-owned consent for external AI processing."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import Boolean, DateTime, false
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class OrganizationAIPolicy(Base):
    __tablename__ = "organization_ai_policies"

    account_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    external_ai_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false(), default=False)
    updated_by: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc))
