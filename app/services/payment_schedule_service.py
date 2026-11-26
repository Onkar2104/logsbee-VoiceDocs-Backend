"""Generate initial payment obligations without recording receipts."""
from calendar import monthrange
from datetime import date
from decimal import Decimal
from fastapi import HTTPException
from app.models.payment import PaymentInstallment

def monthly_date(start, offset):
    year, month = divmod(start.year * 12 + start.month - 1 + offset, 12)
    return date(year, month + 1, min(start.day, monthrange(year, month + 1)[1]))

class PaymentScheduleService:
    @staticmethod
    def initial_rows(data):
        mode = data.payment_schedule
        total = data.agreed_amount
        amount = data.installment_amount
        start = data.first_due_date
        if mode in ("hearing_fixed", "hearing_additional", "completion") and not data.case_id:
            raise HTTPException(422, "This schedule requires a case.")
        if mode in ("monthly", "hearing_fixed", "hearing_additional") and (amount is None or amount <= 0):
            raise HTTPException(422, "A positive installment amount is required.")
        if mode in ("once", "monthly") and start is None:
            raise HTTPException(422, "A first due date is required.")
        if mode == "custom":
            if not data.custom_installments or sum((x.amount for x in data.custom_installments), Decimal("0")) != total:
                raise HTTPException(422, "Custom installments must equal agreed fees.")
            return [(x.amount, x.due_date, "custom", f"custom:{i}") for i,x in enumerate(data.custom_installments)]
        if data.custom_installments:
            raise HTTPException(422, "Custom installments require custom schedule.")
        if mode == "monthly":
            rows = []
            remaining = total
            while remaining > 0:
                if len(rows) >= 600:
                    raise HTTPException(422, "Maximum 600 monthly installments.")
                value = min(remaining, amount)
                try:
                    due = monthly_date(start, len(rows))
                except (ValueError, OverflowError) as exc:
                    raise HTTPException(422, "Installment date out of range.") from exc
                rows.append((value, due, "monthly", f"monthly:{len(rows)}"))
                remaining -= value
            return rows
        if mode in ("once", "hearing_additional") and total > 0:
            return [(total, start, "base" if mode == "hearing_additional" else "once", "base")]
        return []

    @staticmethod
    def add_initial(db, fee, rows):
        for amount, due, trigger, key in rows:
            db.add(PaymentInstallment(account_id=fee.account_id, client_id=fee.client_id,
                fee_agreement_id=fee.id, amount=amount, due_date=due, trigger_type=trigger, event_key=key))
