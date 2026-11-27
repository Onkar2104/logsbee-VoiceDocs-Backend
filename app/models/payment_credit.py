from sqlalchemy import Column, String, JSON, ForeignKeyConstraint, UniqueConstraint, CheckConstraint
from app.models.payment import Base, uid, account, ref, money, created

class PaymentCreditEvent(Base):
    __tablename__ = "payment_credit_events"
    id = uid()
    account_id = account()
    client_id = ref()
    transaction_id = ref()
    actor_id = ref()
    request_key = Column(String(100), nullable=False)
    amount = money()
    details = Column(JSON, nullable=False)
    created_at = created()
    __table_args__ = (
        ForeignKeyConstraint(["account_id","client_id","transaction_id"], ["payment_transactions.account_id","payment_transactions.client_id","payment_transactions.id"], ondelete="RESTRICT"),
        UniqueConstraint("account_id","request_key"),
        CheckConstraint("amount > 0"),
    )
