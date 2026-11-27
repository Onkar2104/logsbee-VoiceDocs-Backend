"""Map declared client placeholders from an already authorized client record.

Callers must enforce client access permissions before invoking this helper.
No database writes or external requests are performed.
"""
from datetime import date
from uuid import UUID

from app.models.client import Client
from app.schemas.legal_template_fields import TemplateFieldSchema


def _clean(value: str | None) -> str | None:
    return value.strip() or None if value is not None else None


def map_client_fields(
    client: Client, field_schema: dict, *, account_id: UUID
) -> dict[str, str | None]:
    """Return only declared client values, with missing values represented by None."""
    if account_id is None or client.account_id != account_id:
        raise ValueError("Client is outside the requested account")
    if client.is_archived:
        raise ValueError("Archived clients cannot populate new templates")
    schema = TemplateFieldSchema.model_validate(field_schema)
    requested = {field.key for field in schema.fields if field.key.startswith("client.") and not field.sensitive}
    result: dict[str, str | None] = {}
    for key in sorted(requested):
        if key == "client.full_name":
            result[key] = " ".join(
                part for part in (_clean(client.first_name), _clean(client.last_name))
                if part
            ) or None
        elif key == "client.phone_number":
            result[key] = _clean(client.phone_number)
        elif key == "client.email":
            result[key] = _clean(client.email)
        elif key == "client.date_of_birth":
            dob = client.date_of_birth
            result[key] = dob.isoformat() if isinstance(dob, date) else None
        elif key == "client.address":
            result[key] = _clean(client.address)
        elif key == "client.occupation":
            result[key] = _clean(client.occupation)
        else:
            raise ValueError("Unsupported client placeholder")
    return result
