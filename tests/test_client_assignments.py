import uuid
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException

from app.services.client_service import ClientService


def make_user(permissions=(), admin=False):
    account_id = str(uuid.uuid4())
    return SimpleNamespace(id=str(uuid.uuid4()), account_id=account_id,
        account=SimpleNamespace(id=account_id, is_active=True, is_deleted=False),
        role=SimpleNamespace(name="admin", is_system_role=True) if admin else None,
        permission_codes=list(permissions))


def test_assignment_requires_permission():
    with pytest.raises(HTTPException) as exc:
        ClientService.assign_user(Mock(), make_user(), uuid.uuid4(), uuid.uuid4(), "token")
    assert exc.value.status_code == 403


@patch("app.services.client_service.logsbee_client")
@patch("app.services.client_service.ClientRepository")
def test_unassigned_cannot_assign(repo, identity):
    repo.get_visible.return_value = None
    with pytest.raises(HTTPException) as exc:
        ClientService.assign_user(Mock(), make_user(["clients.assign"]), uuid.uuid4(), uuid.uuid4(), "token")
    assert exc.value.status_code == 404
    identity.verify_same_account_member.assert_not_called()


@patch("app.services.client_service.logsbee_client")
@patch("app.services.client_service.ClientRepository")
def test_cross_account_rejected(repo, identity):
    repo.get_visible.return_value = Mock()
    identity.verify_same_account_member.side_effect = HTTPException(404, "Not in account")
    db = Mock()
    with pytest.raises(HTTPException) as exc:
        ClientService.assign_user(db, make_user(admin=True), uuid.uuid4(), uuid.uuid4(), "token")
    assert exc.value.status_code == 404
    db.add.assert_not_called()


@patch("app.services.client_service.logsbee_client")
@patch("app.services.client_service.ClientRepository")
def test_duplicate_assignment(repo, identity):
    repo.get_visible.return_value = SimpleNamespace(is_archived=False)
    repo.get_assignment.return_value = Mock()
    with pytest.raises(HTTPException) as exc:
        ClientService.assign_user(Mock(), make_user(admin=True), uuid.uuid4(), uuid.uuid4(), "token")
    assert exc.value.status_code == 409


@patch("app.services.client_service.ClientRepository")
def test_remove_assignment(repo):
    repo.get_visible.return_value = Mock()
    assignment = repo.get_assignment.return_value
    db = Mock()
    ClientService.remove_assignment(db, make_user(admin=True), uuid.uuid4(), uuid.uuid4())
    db.delete.assert_called_once_with(assignment)
    db.commit.assert_called_once()
