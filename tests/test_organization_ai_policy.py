from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.routes.organization_ai_policy import (
    AIPolicyUpdate, get_policy, update_policy, organization_context,
)
from app.services.organization_ai_policy import external_ai_allowed, require_external_ai_consent


def member(admin=False):
    account = str(uuid4())
    return SimpleNamespace(id=str(uuid4()), account_id=account, is_email_verified=True,
        account=SimpleNamespace(id=account, is_active=True, is_deleted=False),
        role=SimpleNamespace(name="admin" if admin else "user", is_system_role=True))


@pytest.mark.parametrize("value,expected", [(None, True), (False, False), (True, True)])
def test_consent_lookup(value, expected):
    db = Mock()
    db.scalar.return_value = value
    assert external_ai_allowed(db, uuid4()) is expected
    if not expected:
        with pytest.raises(HTTPException) as exc:
            require_external_ai_consent(db, uuid4())
        assert exc.value.status_code == 403


def test_invalid_account_does_not_query_database():
    db = Mock()
    assert not external_ai_allowed(db, "invalid")
    db.scalar.assert_not_called()


def test_missing_policy_defaults_to_enabled():
    db = Mock()
    db.get.return_value = None
    assert get_policy(db, member()) == {
        "external_ai_enabled": True, "policy_source": "default_enabled", "updated_at": None, "can_manage": False}


def test_member_cannot_update_consent():
    db = Mock()
    with pytest.raises(HTTPException) as exc:
        update_policy(AIPolicyUpdate(external_ai_enabled=True), db, member())
    assert exc.value.status_code == 403
    db.execute.assert_not_called()


@pytest.mark.parametrize("change", ["unverified", "inactive", "deleted", "mismatch"])
def test_invalid_membership_denied(change):
    user = member(True)
    if change == "unverified":
        user.is_email_verified = False
    elif change == "inactive":
        user.account.is_active = False
    elif change == "deleted":
        user.account.is_deleted = True
    else:
        user.account.id = str(uuid4())
    with pytest.raises(HTTPException) as exc:
        organization_context(user)
    assert exc.value.status_code == 403


def test_custom_admin_role_not_privileged():
    user = member(True)
    user.role.is_system_role = False
    assert organization_context(user)[2] is False


def test_admin_update_is_bound_to_authenticated_account():
    user = member(True)
    db = Mock()
    result = update_policy(AIPolicyUpdate(external_ai_enabled=True), db, user)
    params = db.execute.call_args.args[0].compile().params
    assert str(params["account_id"]) == user.account_id
    assert str(params["updated_by"]) == user.id
    assert result["external_ai_enabled"] is True
    db.commit.assert_called_once()


@pytest.mark.parametrize("payload", [
    {"external_ai_enabled": "true"},
    {"external_ai_enabled": True, "account_id": "another"},
])
def test_consent_payload_requires_explicit_boolean_and_no_account_override(payload):
    with pytest.raises(ValidationError):
        AIPolicyUpdate(**payload)


@pytest.mark.parametrize("value,source", [(None, "default_enabled"), (True, "admin_enabled")])
def test_allowed_policy_source(value, source):
    db = Mock()
    db.scalar.return_value = value
    assert require_external_ai_consent(db, uuid4()) == source


def test_database_failure_does_not_allow_processing():
    db = Mock()
    db.scalar.side_effect = RuntimeError("database unavailable")
    with pytest.raises(RuntimeError):
        require_external_ai_consent(db, uuid4())


def test_saved_opt_out_remains_disabled():
    db = Mock()
    db.get.return_value = SimpleNamespace(external_ai_enabled=False, updated_at=None)
    assert get_policy(db, member())["external_ai_enabled"] is False
    assert get_policy(db, member())["policy_source"] == "admin_disabled"
