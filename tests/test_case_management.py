import uuid
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.case import CaseCreate, CaseUpdate
from app.services.case_service import CaseService


def test_defaults():
    assert CaseCreate(case_title="Recovery", case_type="Civil").status == "pending"


@pytest.mark.parametrize("field", ["case_title", "case_type", "status"])
def test_required_update_fields(field):
    with pytest.raises(ValidationError):
        CaseUpdate(**{field: None})


def test_invalid_status():
    with pytest.raises(ValidationError):
        CaseCreate(case_title="Recovery", case_type="Civil", status="archived")


def test_invalid_dates():
    with pytest.raises(ValidationError):
        CaseCreate(case_title="Recovery", case_type="Civil", filing_date="2026-11-20", next_hearing_date="2026-11-19")


def test_client_override():
    with pytest.raises(ValidationError):
        CaseUpdate(client_id=uuid.uuid4())


@patch("app.services.case_service.ClientService")
@patch("app.services.case_service.CaseRepository")
def test_unassigned_case_denied(repo, clients):
    clients.require_permission.return_value = (uuid.uuid4(), uuid.uuid4(), False)
    repo.get.return_value = SimpleNamespace(client_id=uuid.uuid4())
    clients.get_visible.side_effect = HTTPException(404, "Client not found.")
    with pytest.raises(HTTPException) as exc:
        CaseService.get_visible(Mock(), Mock(), uuid.uuid4())
    assert exc.value.status_code == 404


@patch.object(CaseService, "get_visible")
def test_partial_date_update_validates_existing_date(visible):
    visible.return_value = (SimpleNamespace(is_archived=False, filing_date=date(2026, 11, 20), next_hearing_date=None),
                            SimpleNamespace(is_archived=False))
    with pytest.raises(HTTPException) as exc:
        CaseService.update(Mock(), Mock(), uuid.uuid4(), CaseUpdate(next_hearing_date="2026-11-19"))
    assert exc.value.status_code == 422


def test_archived_client_blocks_changes():
    with pytest.raises(HTTPException) as exc:
        CaseService.require_active(SimpleNamespace(is_archived=True))
    assert exc.value.status_code == 409
