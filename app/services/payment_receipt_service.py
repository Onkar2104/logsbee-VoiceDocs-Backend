from datetime import datetime, timezone
from decimal import Decimal
from fastapi import HTTPException
from app.models.payment import PaymentTransaction, PaymentAllocation, FeeAgreement, ClientExpense
from app.models.payment_receipt import PaymentReceipt
from app.services.payment_access_service import PaymentAccessService
from app.services.payment_service import PaymentService
from app.services.payment_summary_service import PaymentSummaryService

class PaymentReceiptService:
    @staticmethod
    def issue(db, user, transaction_id):
        account_id, actor = PaymentAccessService.require_admin(user, "payments.receipts.view")
        tx = db.query(PaymentTransaction).filter_by(account_id=account_id,id=transaction_id).one_or_none()
        if tx is None:
            raise HTTPException(404, "Payment not found.")
        client = PaymentService.lock_client(db, account_id, tx.client_id)
        db.refresh(tx)
        existing = db.query(PaymentReceipt).filter_by(account_id=account_id,transaction_id=tx.id).one_or_none()
        if existing:
            return existing
        if tx.reversed_at is not None:
            raise HTTPException(409, "Cannot issue a receipt for a reversed payment.")
        rows = db.query(PaymentAllocation).filter_by(account_id=account_id,client_id=client.id,transaction_id=tx.id).order_by(PaymentAllocation.created_at,PaymentAllocation.id).all()
        allocations = []
        for row in rows:
            model = FeeAgreement if row.fee_agreement_id else ClientExpense
            target = db.query(model).filter_by(account_id=account_id,client_id=client.id,id=row.fee_agreement_id or row.expense_id).one()
            allocations.append({"type":"fee" if row.fee_agreement_id else "expense","title":target.title if row.fee_agreement_id else target.category,"case_id":str(target.case_id) if target.case_id else None,"amount":str(row.amount)})
        summary = PaymentSummaryService.summary(db,user,client_id=client.id)
        issued = datetime.now(timezone.utc)
        receipt = PaymentReceipt(account_id=account_id,client_id=client.id,transaction_id=tx.id,issued_by=actor,
            receipt_number="VD-"+issued.strftime("%Y")+"-"+tx.id.hex.upper(),created_at=issued,
            snapshot={"organization":user.account.name,"client_name":" ".join(filter(None,[client.first_name,client.last_name])),
                "payment_date":tx.payment_date.isoformat(),"amount":str(tx.amount),"currency":"INR","method":tx.payment_method,
                "reference":tx.transaction_reference,"allocations":allocations,
                "unallocated_amount":str(tx.amount-sum((Decimal(a["amount"]) for a in allocations),Decimal("0"))),
                "outstanding_at_issue":summary["total_outstanding"],"issued_at":issued.isoformat()})
        db.add(receipt)
        db.commit()
        db.refresh(receipt)
        return receipt

    @staticmethod
    def get(db,user,receipt_id):
        account_id,_ = PaymentAccessService.require_admin(user,"payments.receipts.view")
        row = db.query(PaymentReceipt).filter_by(account_id=account_id,id=receipt_id).one_or_none()
        if row is None:
            raise HTTPException(404,"Receipt not found.")
        return row
