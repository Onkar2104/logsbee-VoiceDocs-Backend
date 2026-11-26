from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import func
from app.models.payment import FeeAgreement, PaymentAllocation, PaymentInstallment, PaymentTransaction
from app.services.payment_access_service import PaymentAccessService
from app.services.client_service import ClientService
from app.services.case_service import CaseService

ZERO = Decimal("0.00")

class PaymentSummaryService:
    @classmethod
    def summary(cls, db, user, client_id=None, case_id=None):
        account_id, _, admin = ClientService.require_permission(user, "payments.view")
        if case_id is not None:
            case, _ = CaseService.get_visible(db, user, case_id)
            client_id = case.client_id
        elif client_id is not None:
            ClientService.get_visible(db, user, client_id)
        else:
            PaymentAccessService.require_admin(user, "payments.reports.view")
        fees = PaymentAccessService.scope_query(db.query(FeeAgreement), FeeAgreement, user)
        if client_id is not None:
            fees = fees.filter(FeeAgreement.client_id == client_id)
        if case_id is not None:
            fees = fees.filter(FeeAgreement.case_id == case_id)
        ids = fees.with_entities(FeeAgreement.id).subquery()
        total = fees.with_entities(func.coalesce(func.sum(FeeAgreement.agreed_amount), 0)).scalar()
        total += db.query(func.coalesce(func.sum(PaymentInstallment.amount), 0)).filter(PaymentInstallment.account_id == account_id, PaymentInstallment.fee_agreement_id.in_(db.query(ids.c.id)), PaymentInstallment.trigger_type == "hearing_additional").scalar()
        allocated = db.query(PaymentAllocation.fee_agreement_id, func.sum(PaymentAllocation.amount)).filter(PaymentAllocation.account_id == account_id, PaymentAllocation.fee_agreement_id.in_(db.query(ids.c.id))).group_by(PaymentAllocation.fee_agreement_id).all()
        paid = sum((amount for _, amount in allocated), ZERO)
        paid_by_fee = dict(allocated)
        today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
        due = db.query(PaymentInstallment.fee_agreement_id, func.sum(PaymentInstallment.amount)).filter(PaymentInstallment.account_id == account_id, PaymentInstallment.fee_agreement_id.in_(db.query(ids.c.id)), PaymentInstallment.due_date < today).group_by(PaymentInstallment.fee_agreement_id).all()
        overdue = sum((max(ZERO, amount-paid_by_fee.get(fee_id, ZERO)) for fee_id, amount in due), ZERO)
        result = {"currency":"INR", "total_fees":str(total), "allocated_paid":str(paid), "outstanding_fees":str(total-paid), "overdue_fees":str(overdue)}
        # Full transaction amounts may cover unrelated cases. Expose only to admin at client or organization level.
        if admin and case_id is None:
            tx = db.query(PaymentTransaction).filter_by(account_id=account_id)
            alloc = db.query(PaymentAllocation).filter_by(account_id=account_id)
            if client_id is not None:
                tx = tx.filter_by(client_id=client_id)
                alloc = alloc.filter_by(client_id=client_id)
            received = tx.with_entities(func.coalesce(func.sum(PaymentTransaction.amount), 0)).scalar()
            all_allocated = alloc.with_entities(func.coalesce(func.sum(PaymentAllocation.amount), 0)).scalar()
            result.update(total_received=str(received), unallocated_credit=str(received-all_allocated))
        return result
