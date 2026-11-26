from sqlalchemy import Column, String, Text, ForeignKeyConstraint, UniqueConstraint, CheckConstraint
from app.models.payment import Base, uid, account, ref, money, created

class PaymentAdjustment(Base):
    __tablename__ = "payment_adjustments"
    id = uid()
    account_id = account()
    client_id = ref()
    fee_agreement_id = ref()
    actor_id = ref()
    request_key = Column(String(100), nullable=False)
    amount = money()
    reason = Column(Text, nullable=False)
    created_at = created()
    __table_args__ = (
        ForeignKeyConstraint(["account_id","client_id","fee_agreement_id"], ["fee_agreements.account_id","fee_agreements.client_id","fee_agreements.id"], ondelete="RESTRICT"),
        UniqueConstraint("account_id","request_key"),
        CheckConstraint("amount <> 0"),
    )
