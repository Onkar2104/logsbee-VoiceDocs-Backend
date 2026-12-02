import json
import logging
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.routes import documents as routes
from app.schemas.document import ExportPermissionUpdate
from app.services import document_export_policy as policy


@pytest.fixture
def context(monkeypatch):
    account, owner, recipient = uuid4(), uuid4(), uuid4()
    document = SimpleNamespace(id=uuid4(), account_id=account, owner_user_id=owner)
    def member(actor, role="user", organization=account):
        return SimpleNamespace(id=str(actor), account_id=str(organization),
            account=SimpleNamespace(id=str(organization), is_active=True, is_deleted=False),
            role=SimpleNamespace(name=role, is_system_role=True))
    share = SimpleNamespace(can_export=False, edit_request_status="approved")
    monkeypatch.setattr(policy.DocumentRepository, "get_active_by_id", lambda db, rid: document if rid == document.id else None)
    monkeypatch.setattr(policy.DocumentRepository, "get_share", lambda db, rid, uid: share if rid == document.id and uid == recipient else None)
    return document, member(owner), member(recipient), member(uuid4(), "admin"), member(uuid4()), share, member(uuid4(), "admin", uuid4())


def test_owner_and_admin_export(context):
    doc, owner, _, admin, *_ = context
    assert policy.can_export(Mock(), doc, owner)
    assert policy.can_export(Mock(), doc, admin)


@pytest.mark.parametrize("edit_status", ["none", "pending", "approved", "rejected"])
def test_edit_status_never_grants_export(context, edit_status):
    doc, _, viewer, _, _, share, _ = context
    share.edit_request_status = edit_status
    assert not policy.can_export(Mock(), doc, viewer)
    share.can_export = True
    assert policy.can_export(Mock(), doc, viewer)


@pytest.mark.parametrize("endpoint", ["docx", "pdf"])
def test_direct_endpoint_denies_unapproved_share(context, monkeypatch, endpoint):
    doc, _, viewer, *_ = context
    converter = Mock()
    monkeypatch.setattr(routes, "html_to_docx", converter)
    with pytest.raises(HTTPException) as exc:
        if endpoint == "docx":
            routes.export_document_docx(doc.id, {"content_html": "<p>Private</p>"}, Mock(), viewer)
        else:
            routes.authorize_pdf_export(doc.id, Mock(), viewer)
    assert exc.value.status_code == 403
    converter.assert_not_called()


def test_explicit_grant_allows_pdf_and_revoke_denies(context):
    doc, owner, viewer, _, _, share, _ = context
    from uuid import UUID
    db = Mock()
    policy.set_export_permission(db, doc.id, UUID(viewer.id), True, owner)
    assert routes.authorize_pdf_export(doc.id, db, viewer) == {"authorized": True}
    policy.set_export_permission(db, doc.id, UUID(viewer.id), False, owner)
    with pytest.raises(HTTPException) as exc:
        routes.authorize_pdf_export(doc.id, db, viewer)
    assert exc.value.status_code == 403
    assert share.edit_request_status == "approved"


def test_shared_editor_cannot_grant_self_export(context):
    doc, _, viewer, _, _, share, _ = context
    from uuid import UUID
    db = Mock()
    with pytest.raises(HTTPException) as exc:
        policy.set_export_permission(db, doc.id, UUID(viewer.id), True, viewer)
    assert exc.value.status_code == 403
    assert share.can_export is False
    db.commit.assert_not_called()


def test_cross_account_admin_and_unshared_user_denied(context):
    doc, _, _, _, outsider, _, foreign = context
    for actor in (outsider, foreign):
        with pytest.raises(HTTPException) as exc:
            policy.require_export(Mock(), doc.id, actor, "pdf")
        assert exc.value.status_code == 404


@pytest.mark.parametrize("payload", [{"can_export": "true"}, {"can_export": 1}, {"can_export": True, "account_id": "other"}])
def test_permission_payload_is_strict(payload):
    with pytest.raises(ValidationError):
        ExportPermissionUpdate(**payload)


def test_export_audit_contains_only_identifiers(context, caplog):
    doc, _, viewer, *_ = context
    with caplog.at_level(logging.INFO, logger="docsbee.security.export"):
        with pytest.raises(HTTPException):
            policy.require_export(Mock(), doc.id, viewer, "pdf")
    event = json.loads(caplog.records[-1].getMessage())
    assert event["outcome"] == "denied"
    assert event["actor_id"] == viewer.id
    assert set(event) == {"event", "timestamp", "operation", "outcome", "document_id", "actor_id", "account_id", "target_id"}
