from sqlalchemy import Column, String, Boolean, DateTime, Uuid, ForeignKeyConstraint, CheckConstraint, Index
from app.db.base import Base
from app.models.payment import uid

class ReminderConsent(Base):
    __tablename__ = "reminder_consents"
    id = uid()
    account_id = Column(Uuid, nullable=False)
    client_id = Column(Uuid, nullable=False)
    actor_id = Column(Uuid, nullable=False)
    channel = Column(String(12), nullable=False)
    granted = Column(Boolean, nullable=False)
    recipient = Column(String(255), nullable=True)
    evidence = Column(String(1000), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["account_id","client_id"],["clients.account_id","clients.id"],ondelete="RESTRICT"),
        CheckConstraint("channel IN ('email','whatsapp')"),
        Index("ix_reminder_consent_latest","account_id","client_id","channel","created_at"),
    )
