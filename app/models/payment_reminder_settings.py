from sqlalchemy import Column, Boolean, JSON, String, Uuid, DateTime
from app.db.base import Base

class PaymentReminderSettings(Base):
    __tablename__ = "payment_reminder_settings"
    account_id = Column(Uuid(as_uuid=True), primary_key=True)
    dashboard_enabled = Column(Boolean, nullable=False)
    email_enabled = Column(Boolean, nullable=False)
    whatsapp_enabled = Column(Boolean, nullable=False)
    day_offsets = Column(JSON, nullable=False)
    send_time = Column(String(5), nullable=False)
    updated_by = Column(Uuid(as_uuid=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
