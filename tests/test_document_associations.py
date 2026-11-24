import uuid
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from app.schemas.document import DocumentCreate, DocumentAssociation
from app.services.document_association_service import DocumentAssociationService


def test_existing_create_payload():
    data = DocumentCreate(title="Existing workflow")
    assert data.client_id is None and data.case_id is None


def test_case_requires_client():
    with pytest.raises(HTTPException) as exc:
        DocumentAssociationService.validate(Mock(), Mock(), None, uuid.uuid4())
    assert exc.value.status_code == 422


@patch("app.services.document_association_service.ClientService")
@patch("app.services.document_association_service.CaseService")
def test_mismatched_case(cases, clients):
    client_id = uuid.uuid4()
    clients.get_visible.return_value = SimpleNamespace(id=client_id, is_archived=False)
    cases.get_visible.return_value = (SimpleNamespace(client_id=uuid.uuid4(), is_archived=False), None)
    with pytest.raises(HTTPException) as exc:
        DocumentAssociationService.validate(Mock(), Mock(), client_id, uuid.uuid4())
    assert exc.value.status_code == 422


@patch("app.services.document_association_service.ClientService")
def test_archived_client(clients):
    clients.get_visible.return_value = SimpleNamespace(is_archived=True)
    with pytest.raises(HTTPException) as exc:
        DocumentAssociationService.validate(Mock(), Mock(), uuid.uuid4(), None)
    assert exc.value.status_code == 409


def test_unlink_payload():
    assert DocumentAssociation(client_id=None).case_id is None


def test_shared_user_cannot_manage():
    user = SimpleNamespace(id=str(uuid.uuid4()), role=None)
    assert not DocumentAssociationService.can_manage(SimpleNamespace(owner_user_id=uuid.uuid4()), user)
