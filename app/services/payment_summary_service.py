from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import case as sql_case, func
from app.models.payment import FeeAgreement, PaymentAllocation, PaymentInstallment, PaymentTransaction, ClientExpense
from app.services.payment_access_service import PaymentAccessService
from app.services.client_service import ClientService
from app.services.case_service import CaseService

from app.models.payment_adjustment import PaymentAdjustment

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
        fee_total = fees.with_entities(func.coalesce(func.sum(FeeAgreement.agreed_amount), 0)).scalar_subquery()
        additional = db.query(func.coalesce(func.sum(PaymentInstallment.amount), 0)).filter(PaymentInstallment.account_id == account_id, PaymentInstallment.fee_agreement_id.in_(db.query(ids.c.id)), PaymentInstallment.trigger_type == "hearing_additional").scalar_subquery()
        adjustment_total = db.query(func.coalesce(func.sum(PaymentAdjustment.amount), 0)).filter(PaymentAdjustment.account_id == account_id, PaymentAdjustment.fee_agreement_id.in_(db.query(ids.c.id))).scalar_subquery()
        base, extra, adjustments = db.query(fee_total, additional, adjustment_total).one()
        total = base + extra + adjustments
        active_ids = db.query(PaymentTransaction.id).filter(PaymentTransaction.account_id == account_id, PaymentTransaction.reversed_at.is_(None))
        allocated = db.query(PaymentAllocation.fee_agreement_id, func.sum(PaymentAllocation.amount)).filter(PaymentAllocation.account_id == account_id, PaymentAllocation.transaction_id.in_(active_ids), PaymentAllocation.fee_agreement_id.in_(db.query(ids.c.id))).group_by(PaymentAllocation.fee_agreement_id).all()
        paid = sum((amount for _, amount in allocated), ZERO)
        paid_by_fee = dict(allocated)
        today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
        due = db.query(PaymentInstallment.fee_agreement_id, func.sum(PaymentInstallment.amount)).filter(PaymentInstallment.account_id == account_id, PaymentInstallment.fee_agreement_id.in_(db.query(ids.c.id)), PaymentInstallment.due_date < today).group_by(PaymentInstallment.fee_agreement_id).all()
        overdue = sum((max(ZERO, amount-paid_by_fee.get(fee_id, ZERO)) for fee_id, amount in due), ZERO)
        result = {"currency":"INR", "total_fees":str(total), "net_adjustments":str(adjustments), "allocated_paid":str(paid), "outstanding_fees":str(total-paid), "overdue_fees":str(overdue)}
        # Expense details require their own permission.
        _, _, expense_admin = ClientService.require_permission(user, "payments.view")
        if expense_admin or "payments.expenses.view" in (user.permission_codes or []):
            expenses = PaymentAccessService.scope_query(db.query(ClientExpense), ClientExpense, user, "payments.expenses.view")
            if client_id is not None:
                expenses = expenses.filter(ClientExpense.client_id == client_id)
            if case_id is not None:
                expenses = expenses.filter(ClientExpense.case_id == case_id)
            billable = expenses.filter(ClientExpense.is_billable.is_(True))
            expense_ids = billable.with_entities(ClientExpense.id).subquery()
            expense_total, nonbillable, overdue_total = expenses.with_entities(
                func.coalesce(func.sum(sql_case((ClientExpense.is_billable.is_(True), ClientExpense.amount), else_=None)), 0),
                func.coalesce(func.sum(sql_case((ClientExpense.is_billable.is_(False), ClientExpense.amount), else_=None)), 0),
                func.coalesce(func.sum(sql_case((ClientExpense.is_billable.is_(True) & (ClientExpense.due_date < today), ClientExpense.amount), else_=None)), 0),
            ).one()
            overdue_ids = billable.filter(ClientExpense.due_date < today).with_entities(ClientExpense.id).subquery()
            expense_paid, overdue_paid = db.query(
                func.coalesce(func.sum(PaymentAllocation.amount), 0),
                func.coalesce(func.sum(sql_case((PaymentAllocation.expense_id.in_(db.query(overdue_ids.c.id)), PaymentAllocation.amount), else_=None)), 0),
            ).filter(PaymentAllocation.account_id == account_id, PaymentAllocation.transaction_id.in_(active_ids), PaymentAllocation.expense_id.in_(db.query(expense_ids.c.id))).one()
            result.update(overdue_expenses=str(overdue_total-overdue_paid), total_overdue=str(overdue+overdue_total-overdue_paid))
            result.update(billable_expenses=str(expense_total), nonbillable_expenses=str(nonbillable), expense_paid=str(expense_paid), outstanding_expenses=str(expense_total-expense_paid), total_outstanding=str(total-paid+expense_total-expense_paid))
        # Full transaction amounts may cover unrelated cases. Expose only to admin at client or organization level.
        if admin and case_id is None:
            tx = db.query(PaymentTransaction).filter_by(account_id=account_id, reversed_at=None)
            alloc = db.query(PaymentAllocation).filter_by(account_id=account_id).filter(PaymentAllocation.transaction_id.in_(active_ids))
            if client_id is not None:
                tx = tx.filter_by(client_id=client_id)
                alloc = alloc.filter_by(client_id=client_id)
            received, all_allocated = db.query(
                tx.with_entities(func.coalesce(func.sum(PaymentTransaction.amount), 0)).scalar_subquery(),
                alloc.with_entities(func.coalesce(func.sum(PaymentAllocation.amount), 0)).scalar_subquery(),
            ).one()
            result.update(total_received=str(received), unallocated_credit=str(received-all_allocated))
        # Case summaries expose only allocations to that case, never client-wide cash or credit.
        if case_id is not None or not admin:
            result["total_received"] = str(paid + Decimal(result.get("expense_paid", "0")))
        outstanding = Decimal(result.get("total_outstanding", result["outstanding_fees"]))
        result["total_outstanding"] = str(max(ZERO, outstanding))
        result["total"] = str(Decimal(result["total_received"]) + max(ZERO, outstanding))
        return result
