"""Create core payment ledger tables.

Revision ID: 0018_payment_foundation
Revises: 0017_assignment_guard
"""
from alembic import op
from sqlalchemy import MetaData
from app.models.payment import FeeAgreement, CaseHearing, PaymentInstallment, ClientExpense, PaymentTransaction, PaymentAllocation
from app.models.client import Client, ClientCase

revision = "0018_payment_foundation"
down_revision = "0017_assignment_guard"
branch_labels = None
depends_on = None

TABLES = (FeeAgreement, CaseHearing, PaymentInstallment, ClientExpense, PaymentTransaction, PaymentAllocation)

def upgrade():
    # Copy table definitions into isolated metadata, including referenced parents.
    metadata = MetaData()
    for model in (Client, ClientCase, *TABLES):
        model.__table__.to_metadata(metadata)
    for model in TABLES:
        table = metadata.tables[model.__tablename__]
        if model.__tablename__ == "payment_transactions":
            for name in ("reversed_at", "reversed_by", "reversal_reason"):
                if name in table.c:
                    table._columns.remove(table.c[name])
        table.create(op.get_bind())

def downgrade():
    for model in reversed(TABLES):
        op.drop_table(model.__tablename__)
