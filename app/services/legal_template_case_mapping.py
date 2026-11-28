"""Read declared case placeholders from authorized case records.

Callers must enforce case and client access permissions before calling.
Encrypted or sensitive details require a separate protected resolver.
"""
from collections.abc import Iterable
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.client import ClientCase
from app.models.legal_template import CaseTemplateDetail
from app.schemas.legal_template_fields import TemplateFieldSchema


def _check_case(case: ClientCase, account_id: UUID, client_id: UUID):
    if account_id is None or client_id is None or case.account_id != account_id or case.client_id != client_id:
        raise ValueError("Case is outside the requested account or client")
    if case.is_archived:
        raise ValueError("Archived cases cannot populate new templates")


def map_case_fields(case: ClientCase, field_schema: dict, *, account_id: UUID,
                    client_id: UUID) -> dict:
    _check_case(case, account_id, client_id)
    schema = TemplateFieldSchema.model_validate(field_schema)
    allowed = {
        "case.case_title": case.case_title,
        "case.case_number": case.case_number,
        "case.court_name": case.court_name,
        "case.filing_date": case.filing_date,
        "case.next_hearing_date": case.next_hearing_date,
    }
    result = {}
    for field in schema.fields:
        if field.key.startswith("case.") and not field.sensitive:
            value = allowed[field.key]
            result[field.key] = value.isoformat() if isinstance(value, date) else (
                value.strip() or None if isinstance(value, str) else None
            )
    return result


def map_saved_details(case: ClientCase, rows: Iterable[CaseTemplateDetail],
                      field_schema: dict, *, account_id: UUID, client_id: UUID) -> dict:
    _check_case(case, account_id, client_id)
    schema = TemplateFieldSchema.model_validate(field_schema)
    fields = {f.key: f for f in schema.fields if f.key.startswith("details.")}
    result = dict.fromkeys(fields)
    seen = set()
    for row in rows:
        if case.id is None or (row.account_id, row.client_id, row.case_id) != (account_id, client_id, case.id):
            raise ValueError("Detail is outside the requested case")
        if row.field_key not in fields:
            continue
        if row.field_key in seen:
            raise ValueError("Duplicate case detail")
        seen.add(row.field_key)
        if row.encrypted_value is not None or fields[row.field_key].sensitive:
            continue
        result[row.field_key] = row.value_json
    return result


def load_case_details(db: Session, case: ClientCase, field_schema: dict, *,
                      account_id: UUID, client_id: UUID) -> dict:
    _check_case(case, account_id, client_id)
    schema = TemplateFieldSchema.model_validate(field_schema)
    keys = [f.key for f in schema.fields if f.key.startswith("details.") and not f.sensitive]
    rows = []
    if keys and case.id is not None:
        rows = db.scalars(select(CaseTemplateDetail).where(
            CaseTemplateDetail.account_id == account_id,
            CaseTemplateDetail.client_id == client_id,
            CaseTemplateDetail.case_id == case.id,
            CaseTemplateDetail.field_key.in_(keys),
            CaseTemplateDetail.encrypted_value.is_(None),
        )).all()
    return map_saved_details(case, rows, field_schema, account_id=account_id, client_id=client_id)
