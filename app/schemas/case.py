from app.schemas.payment import InitialPaymentDetails
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.schemas.client import ClientPagination

CaseStatus = Literal["pending", "active", "on_hold", "closed"]


def validate_dates(filing, hearing):
    if filing and hearing and hearing < filing:
        raise ValueError("Next hearing date cannot precede filing date.")


class CaseFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("case_title", "case_type", "status", check_fields=False)
    @classmethod
    def required(cls, value):
        if value is None or not value.strip():
            raise ValueError("This field is required.")
        return value

    @field_validator("case_number", "court_name", "description", check_fields=False)
    @classmethod
    def optional_text(cls, value):
        return value or None


class CaseCreate(CaseFields):
    payment_details: InitialPaymentDetails | None = None
    legal_category: str | None = Field(default=None, max_length=100)
    case_title: str = Field(min_length=1, max_length=255)
    case_type: str = Field(min_length=1, max_length=100)
    case_number: str | None = Field(default=None, max_length=100)
    court_name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=20000)
    status: CaseStatus = "pending"
    filing_date: date | None = None
    next_hearing_date: date | None = None

    @model_validator(mode="after")
    def check_dates(self):
        validate_dates(self.filing_date, self.next_hearing_date)
        return self


class CaseUpdate(CaseFields):
    legal_category: str | None = Field(default=None, max_length=100)
    case_title: str | None = Field(default=None, min_length=1, max_length=255)
    case_type: str | None = Field(default=None, min_length=1, max_length=100)
    case_number: str | None = Field(default=None, max_length=100)
    court_name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=20000)
    status: CaseStatus | None = None
    filing_date: date | None = None
    next_hearing_date: date | None = None


class CaseResponse(BaseModel):
    legal_category: str | None = None
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    account_id: uuid.UUID
    client_id: uuid.UUID
    case_title: str
    case_type: str
    case_number: str | None
    court_name: str | None
    description: str | None
    status: CaseStatus
    filing_date: date | None
    next_hearing_date: date | None
    created_by: uuid.UUID
    updated_by: uuid.UUID | None
    is_archived: bool
    archived_at: datetime | None
    archived_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class CaseListResponse(BaseModel):
    items: list[CaseResponse]
    pagination: ClientPagination
