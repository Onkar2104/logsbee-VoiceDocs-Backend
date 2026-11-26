from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

class CustomInstallment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    due_date: date

class FeeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    case_id: UUID | None = None
    title: str = Field(min_length=1, max_length=255)
    agreed_amount: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    payment_schedule: Literal["once", "flexible", "monthly", "custom", "hearing_fixed", "hearing_additional", "completion"]
    first_due_date: date | None = None
    installment_amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    custom_installments: list[CustomInstallment] = Field(default_factory=list, max_length=600)
    notes: str | None = Field(default=None, max_length=5000)

class AllocationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fee_agreement_id: UUID
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)

class PaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    payment_method: Literal["cash","upi","bank","cheque","card","other"]
    payment_date: date
    transaction_reference: str | None = Field(default=None, max_length=255)
    idempotency_key: str = Field(min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=5000)
    allocations: list[AllocationCreate] = Field(default_factory=list, max_length=100)
