from sqlalchemy import Column, String, JSON, ForeignKeyConstraint, UniqueConstraint
from app.models.payment import uid, account, ref, created
from app.db.base import Base

class PaymentReceipt(Base):
    __tablename__ = "payment_receipts"
    id = uid()
    account_id = account()
    client_id = ref()
    transaction_id = ref()
    issued_by = ref()
    receipt_number = Column(String(80), nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_at = created()
    __table_args__ = (
        ForeignKeyConstraint(["account_id","client_id","transaction_id"], ["payment_transactions.account_id","payment_transactions.client_id","payment_transactions.id"], ondelete="RESTRICT"),
        UniqueConstraint("account_id","id",name="uq_receipt_account_id"),
        UniqueConstraint("account_id","transaction_id"),
        UniqueConstraint("account_id","receipt_number"),
    )
