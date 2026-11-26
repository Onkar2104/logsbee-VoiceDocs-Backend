from sqlalchemy import Column, String, Date, DateTime, JSON, UniqueConstraint, Index
from app.models.payment import uid, account, ref, created
from app.db.base import Base

class PaymentNotification(Base):
    __tablename__ = "payment_notifications"
    id = uid()
    account_id = account()
    user_id = ref()
    event_key = Column(String(160), nullable=False)
    due_date = Column(Date, nullable=False)
    payload = Column(JSON, nullable=False)
    created_at = created()
    read_at = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (UniqueConstraint("account_id","user_id","event_key"), Index("ix_payment_notification_inbox","account_id","user_id","created_at"))
