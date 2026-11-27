from sqlalchemy import Column, String, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Index
from app.models.payment import uid, account, ref, created
from app.db.base import Base

class ReceiptEmailAttempt(Base):
    __tablename__ = "receipt_email_attempts"
    id = uid()
    account_id = account()
    receipt_id = ref()
    actor_id = ref()
    request_key = ref()
    recipient = Column(String(255),nullable=False)
    status = Column(String(20),nullable=False)
    created_at = created()
    __table_args__ = (
        ForeignKeyConstraint(["account_id","receipt_id"],["payment_receipts.account_id","payment_receipts.id"]),
        UniqueConstraint("account_id","request_key"),
        CheckConstraint("status IN ('pending','accepted','uncertain')"),
        Index("ix_receipt_email_history","account_id","receipt_id","created_at"),
    )
