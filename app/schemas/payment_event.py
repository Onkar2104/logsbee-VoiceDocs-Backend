from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class HearingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hearing_date: date
    notes: str | None = Field(default=None, max_length=5000)

class HearingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["scheduled","completed","postponed","cancelled"]
    hearing_date: date | None = None
    billable: bool = True
