from uuid import UUID
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.api.dependencies.current_user import get_current_user
from app.db.session import get_db
from app.schemas.payment import FeeCreate, PaymentCreate
from app.services.payment_service import PaymentService
from app.services.payment_summary_service import PaymentSummaryService
from app.services.payment_access_service import PaymentAccessService
from app.models.payment import PaymentTransaction

router = APIRouter(tags=["Payments"])

@router.post("/payments/fees", status_code=201)
def create_fee(data: FeeCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    fee = PaymentService.create_fee(db, user, data)
    return {"id": fee.id, "agreed_amount": str(fee.agreed_amount)}

@router.post("/payments/transactions", status_code=201)
def record_payment(data: PaymentCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    tx = PaymentService.record(db, user, data)
    return {"id": tx.id, "amount": str(tx.amount)}

@router.get("/payments/summary")
def organization_summary(db: Session = Depends(get_db), user=Depends(get_current_user)):
    PaymentAccessService.require_admin(user, "payments.reports.view")
    return PaymentSummaryService.summary(db, user)

@router.get("/clients/{client_id}/payments")
def client_summary(client_id: UUID, db: Session = Depends(get_db), user=Depends(get_current_user)):
    return PaymentSummaryService.summary(db, user, client_id=client_id)

@router.get("/cases/{case_id}/payments")
def case_summary(case_id: UUID, db: Session = Depends(get_db), user=Depends(get_current_user)):
    return PaymentSummaryService.summary(db, user, case_id=case_id)

@router.get("/payments/transactions")
def history(client_id: UUID | None = None, page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100), db: Session = Depends(get_db), user=Depends(get_current_user)):
    account_id, _ = PaymentAccessService.require_admin(user, "payments.view")
    q = db.query(PaymentTransaction).filter_by(account_id=account_id)
    if client_id:
        q = q.filter_by(client_id=client_id)
    total = q.count()
    rows = q.order_by(PaymentTransaction.payment_date.desc(), PaymentTransaction.id.desc()).offset((page-1)*page_size).limit(page_size).all()
    return {"items": [{"id": x.id, "client_id": x.client_id, "amount": str(x.amount), "payment_date": x.payment_date, "payment_method": x.payment_method, "transaction_reference": x.transaction_reference} for x in rows], "pagination": {"page": page, "page_size": page_size, "total_records": total, "total_pages": (total+page_size-1)//page_size, "has_next": page*page_size<total, "has_previous": page>1}}
