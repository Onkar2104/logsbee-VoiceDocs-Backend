from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.services.document_service import DocumentService
from app.services.legal_template_client_mapping import map_client_fields
from app.services.legal_template_case_mapping import map_case_fields
from app.services.legal_template_preview import LegalTemplatePreview
from app.repositories.legal_template_repository import LegalTemplateRepository
from app.services.case_service import CaseService
from app.services.client_service import ClientService


def user():
    account = str(uuid4())
    return SimpleNamespace(id=str(uuid4()), account_id=account,
        account=SimpleNamespace(id=account, is_active=True, is_deleted=False),
        role=SimpleNamespace(name="admin", is_system_role=True),
        permission_codes=[])


def test_system_admin_required():
    actor = user()
    assert DocumentService._is_admin(actor)
    actor.role.is_system_role = False
    assert not DocumentService._is_admin(actor)


@pytest.mark.parametrize("field,value", [
    ("is_active", False), ("is_deleted", True), ("id", "different-account"),
])
def test_invalid_account_rejected(field, value):
    actor = user()
    setattr(actor.account, field, value)
    with pytest.raises(HTTPException) as exc:
        DocumentService._require_account(actor)
    assert exc.value.status_code == 403


def test_valid_account():
    actor = user()
    assert str(DocumentService._require_account(actor)) == actor.account_id


def protected_schema(key):
    return {"fields": [{"key": key, "label": "Protected", "field_type": "text",
                        "sensitive": True}]}


def test_sensitive_client_field_not_resolved():
    account = uuid4()
    client = SimpleNamespace(account_id=account, is_archived=False,
                             first_name="Private", last_name="Name")
    assert map_client_fields(client, protected_schema("client.full_name"),
                             account_id=account) == {}


def test_sensitive_case_field_not_resolved():
    case = SimpleNamespace(account_id=uuid4(), client_id=uuid4(), is_archived=False,
        case_title="Private", case_number=None, court_name=None,
        filing_date=None, next_hearing_date=None)
    assert map_case_fields(case, protected_schema("case.case_title"),
                           account_id=case.account_id, client_id=case.client_id) == {}


def test_publication_query_requires_timestamp():
    predicate = LegalTemplateRepository.approved_version_predicate()
    sql = str(predicate.compile(dialect=postgresql.dialect()))
    assert "published_at IS NOT NULL" in sql
    assert "reviewed_at IS NOT NULL" in sql


def test_case_preview_requires_client_permission(monkeypatch):
    actor = user()
    actor.role.name = "user"
    actor.permission_codes = ["cases.view"]
    template = SimpleNamespace(status="published")
    version = SimpleNamespace(field_schema={"fields": []})
    monkeypatch.setattr(LegalTemplateRepository, "get_visible", Mock(return_value=template))
    monkeypatch.setattr(LegalTemplateRepository, "get_version", Mock(return_value=version))
    lookup = Mock()
    monkeypatch.setattr(CaseService, "get_visible", lookup)
    data = SimpleNamespace(version_id=uuid4(), case_id=uuid4())
    with pytest.raises(HTTPException) as exc:
        LegalTemplatePreview.preview(Mock(), actor, uuid4(), data)
    assert exc.value.status_code == 403
    lookup.assert_not_called()


def test_case_change_invalidates_finalization(monkeypatch):
    case = SimpleNamespace(primary_template_version_id=uuid4(), is_archived=False,
        case_title="Old", filing_date=None, next_hearing_date=None,
        template_completion_status="finalized", finalized_at=object(), finalized_by=uuid4())
    client = SimpleNamespace(is_archived=False)
    monkeypatch.setattr(CaseService, "get_visible", Mock(return_value=(case, client)))
    db = Mock()
    data = Mock()
    data.model_dump.return_value = {"case_title": "New"}
    CaseService.update(db, user(), uuid4(), data)
    assert case.case_title == "New"
    assert case.template_completion_status == "draft"
    assert case.finalized_at is None
    assert case.finalized_by is None
    db.commit.assert_called_once()
