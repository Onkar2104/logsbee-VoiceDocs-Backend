from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import func
from app.models.client import ClientCase
from app.models.payment import CaseHearing, FeeAgreement, PaymentInstallment
from app.services.payment_access_service import PaymentAccessService
from app.services.payment_service import PaymentService
from app.models.payment_adjustment import PaymentAdjustment

class PaymentEventService:
    @staticmethod
    def context(db, user, case_id):
        account, actor = PaymentAccessService.require_admin(user)
        case = db.query(ClientCase).filter_by(account_id=account, id=case_id).one_or_none()
        if case is None:
            raise HTTPException(404, "Case not found.")
        client = PaymentService.lock_client(db, account, case.client_id)
        db.refresh(case)
        if client.is_archived or case.is_archived:
            raise HTTPException(409, "Restore archived records first.")
        return account, actor, case

    @staticmethod
    def charge(db, fee, key, due, hearing_id=None):
        q = db.query(PaymentInstallment).filter_by(account_id=fee.account_id, client_id=fee.client_id, fee_agreement_id=fee.id)
        if q.filter_by(event_key=key).first():
            return
        adjusted = db.query(func.coalesce(func.sum(PaymentAdjustment.amount),0)).filter_by(account_id=fee.account_id,client_id=fee.client_id,fee_agreement_id=fee.id).scalar()
        revised_total = fee.agreed_amount + adjusted
        if fee.payment_schedule == "completion":
            amount = revised_total
        elif fee.payment_schedule == "hearing_fixed":
            accrued = q.with_entities(func.coalesce(func.sum(PaymentInstallment.amount), 0)).scalar()
            amount = min(fee.installment_amount, max(Decimal("0"), revised_total-accrued))
        else:
            amount = fee.installment_amount
        if amount and amount > 0:
            db.add(PaymentInstallment(account_id=fee.account_id, client_id=fee.client_id,
                fee_agreement_id=fee.id, hearing_id=hearing_id, amount=amount, due_date=due,
                trigger_type=fee.payment_schedule, event_key=key))

    @classmethod
    def create_hearing(cls, db, user, case_id, data):
        account, actor, case = cls.context(db, user, case_id)
        hearing = CaseHearing(account_id=account, client_id=case.client_id, case_id=case.id,
            created_by=actor, status="scheduled", **data.model_dump())
        db.add(hearing)
        db.commit()
        db.refresh(hearing)
        return hearing

    @classmethod
    def update_hearing(cls, db, user, case_id, hearing_id, data):
        account, _, case = cls.context(db, user, case_id)
        hearing = db.query(CaseHearing).filter_by(account_id=account, client_id=case.client_id, case_id=case.id, id=hearing_id).one_or_none()
        if hearing is None:
            raise HTTPException(404, "Hearing not found.")
        if hearing.status == "completed":
            if data.status == "completed" and data.hearing_date in (None, hearing.hearing_date):
                return hearing
            raise HTTPException(409, "Completed hearings require a financial correction workflow.")
        if data.hearing_date is not None:
            hearing.hearing_date = data.hearing_date
        hearing.status = data.status
        if data.status == "completed":
            today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
            if hearing.hearing_date > today:
                raise HTTPException(422, "Future hearing cannot be completed.")
            if data.billable:
                fees = db.query(FeeAgreement).filter_by(account_id=account, client_id=case.client_id, case_id=case.id).filter(FeeAgreement.payment_schedule.in_(["hearing_fixed","hearing_additional"])).all()
                for fee in fees:
                    cls.charge(db, fee, f"hearing:{hearing.id}", hearing.hearing_date, hearing.id)
        db.commit()
        db.refresh(hearing)
        return hearing

    @classmethod
    def confirm_completion(cls, db, user, case_id):
        account, _, case = cls.context(db, user, case_id)
        if case.status != "closed":
            raise HTTPException(409, "Close the case before confirming completion fees.")
        today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
        for fee in db.query(FeeAgreement).filter_by(account_id=account, client_id=case.client_id, case_id=case.id, payment_schedule="completion").all():
            cls.charge(db, fee, "completion", today)
        db.commit()
        return {"confirmed": True}
