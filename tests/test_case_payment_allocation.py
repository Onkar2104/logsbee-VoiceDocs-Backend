from datetime import date
from decimal import Decimal
from uuid import uuid4
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException
from app.schemas.payment import PaymentCreate
from app.services.payment_service import PaymentService
from app.models.client import ClientCase
from app.models.payment import FeeAgreement, ClientExpense
from types import SimpleNamespace


def test_legacy_payment_payload_remains_valid():
    payment = PaymentCreate(client_id=uuid4(), amount="100.00", payment_method="cash",
                            payment_date=date.today(), idempotency_key="legacy")
    assert payment.auto_allocate_case_id is None
    assert payment.allocations == []


@pytest.mark.parametrize("archived,expected", [(None, 404), (True, 409)])
def test_auto_allocation_rejects_unavailable_case(archived, expected):
    db = MagicMock()
    db.query.return_value.filter_by.return_value.one_or_none.return_value = (
        None if archived is None else SimpleNamespace(is_archived=archived)
    )
    with pytest.raises(HTTPException) as exc:
        PaymentService.case_allocations(db, uuid4(), uuid4(), uuid4(), Decimal("100"))
    assert exc.value.status_code == expected


@pytest.mark.parametrize("amount,fee_paid,expense_paid", [
    ("30", "30", "0"), ("70", "50", "20"), ("100", "50", "25")
])
def test_case_allocation_fees_first_and_excess_credit(amount, fee_paid, expense_paid):
    db = MagicMock()
    fee_id, expense_id = uuid4(), uuid4()
    fee = SimpleNamespace(id=fee_id, agreed_amount=Decimal("50"), payment_schedule="once")
    expense = SimpleNamespace(id=expense_id, amount=Decimal("25"))
    def query(*entities):
        q = MagicMock()
        if entities[0] is ClientCase:
            q.filter_by.return_value.one_or_none.return_value = SimpleNamespace(is_archived=False)
        elif entities[0] is FeeAgreement:
            q.filter_by.return_value.order_by.return_value = [fee]
        elif entities[0] is ClientExpense:
            q.filter_by.return_value.filter_by.return_value.order_by.return_value = [expense]
        else:
            q.filter_by.return_value.scalar.return_value = Decimal("0")
            q.filter_by.return_value.filter.return_value.scalar.return_value = Decimal("0")
        return q
    db.query.side_effect = query
    allocations = PaymentService.case_allocations(db, uuid4(), uuid4(), uuid4(), Decimal(amount))
    assert sum((a.amount for a in allocations if a.fee_agreement_id == fee_id), Decimal("0")) == Decimal(fee_paid)
    assert sum((a.amount for a in allocations if a.expense_id == expense_id), Decimal("0")) == Decimal(expense_paid)
    assert sum((a.amount for a in allocations), Decimal("0")) <= Decimal(amount)
