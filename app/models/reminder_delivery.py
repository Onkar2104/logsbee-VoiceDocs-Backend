from sqlalchemy import Column, String, Date, DateTime, Uuid, UniqueConstraint, ForeignKeyConstraint, CheckConstraint
from app.db.base import Base
from app.models.payment import uid

class ReminderDelivery(Base):
    __tablename__ = "reminder_deliveries"
    id = uid()
    account_id = Column(Uuid, nullable=False)
    client_id = Column(Uuid, nullable=False)
    event_key = Column(String(180), nullable=False)
    recipient = Column(String(255), nullable=False)
    status = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (UniqueConstraint("account_id","event_key"), ForeignKeyConstraint(["account_id","client_id"],["clients.account_id","clients.id"]), CheckConstraint("status IN ('pending','accepted','uncertain','cancelled')"))
