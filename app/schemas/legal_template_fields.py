"""Declarative field definitions for legal drafting templates."""
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic import StrictInt

FieldType = Literal["text", "textarea", "date", "integer", "decimal", "select", "boolean", "address"]
PROFILE_FIELDS = {
    "client.full_name": "text",
    "client.phone_number": "text",
    "client.email": "text",
    "client.date_of_birth": "date",
    "client.address": "address",
    "client.occupation": "text",
}
CASE_FIELDS = {
    "case.case_title": "text",
    "case.case_number": "text",
    "case.court_name": "text",
    "case.filing_date": "date",
    "case.next_hearing_date": "date",
}
DETAIL_KEY = re.compile(r"details\.[a-z][a-z0-9_]{0,79}")


class TemplateFieldOption(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=200)


class TemplateField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=150)
    label: str = Field(min_length=1, max_length=200)
    field_type: FieldType
    required: bool = False
    sensitive: bool = False
    help_text: str | None = Field(default=None, max_length=500)
    options: list[TemplateFieldOption] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_definition(self):
        known = PROFILE_FIELDS | CASE_FIELDS
        if self.key in known:
            if self.field_type != known[self.key]:
                raise ValueError("Field type must match the source field")
        elif not DETAIL_KEY.fullmatch(self.key):
            raise ValueError("Unsupported template field key")
        if any(part in self.key.lower() for part in ("aadhaar", "aadhar", "uidai")):
            raise ValueError("Aadhaar fields require a separate authorized workflow")
        if self.field_type == "select":
            if not self.options or len({o.value for o in self.options}) != len(self.options):
                raise ValueError("Select fields require unique options")
        elif self.options:
            raise ValueError("Only select fields may define options")
        return self


class TemplateFieldSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1] = 1
    fields: list[TemplateField] = Field(max_length=200)

    @model_validator(mode="after")
    def validate_unique_keys(self):
        if len({field.key for field in self.fields}) != len(self.fields):
            raise ValueError("Duplicate template field keys")
        return self


class TemplateFieldInsertion(BaseModel):
    """A reviewed insertion location in a verified text node."""
    model_config = ConfigDict(extra="forbid")
    node: StrictInt = Field(ge=0)
    offset: StrictInt = Field(ge=0)
    key: str = Field(min_length=1, max_length=150)
    remove_start: StrictInt | None = Field(default=None, ge=0)
    remove_end: StrictInt | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_replacement_range_pair(self):
        if (self.remove_start is None) != (self.remove_end is None):
            raise ValueError("Both blank replacement offsets must be provided together.")
        return self


class TemplateFieldConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: UUID
    version_id: UUID
    source_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    field_schema: TemplateFieldSchema
    insertions: list[TemplateFieldInsertion] = Field(max_length=1000)
    confirm_no_fields: bool = False

    @model_validator(mode="after")
    def require_fields_or_explicit_empty_confirmation(self):
        if not self.field_schema.fields and not self.confirm_no_fields:
            raise ValueError("Explicit confirmation is required when no fillable fields are configured.")
        if self.field_schema.fields and self.confirm_no_fields:
            raise ValueError("No-field confirmation cannot be used with configured fields.")
        if bool(self.field_schema.fields) != bool(self.insertions):
            raise ValueError("Each configured field must have an insertion location.")
        return self
