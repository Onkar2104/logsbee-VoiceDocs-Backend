"""Regression checks using isolated SQLite and mocked identity/email providers."""
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models.security_event import SecurityEvent
from app.models.workspace_security_delivery import WorkspaceSecurityDelivery
from app.services import workspace_security_notifications as worker

@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://")
    SecurityEvent.__table__.create(engine)
    WorkspaceSecurityDelivery.__table__.create(engine)
    monkeypatch.setattr(worker.settings, "workspace_security_alerts_enabled", True)
    monkeypatch.setattr(worker, "email_provider_ready", lambda: True)
    monkeypatch.setattr(worker, "_send_email", Mock())
    monkeypatch.setattr(worker.logsbee_client, "get_security_admins", Mock(return_value=[]))
    with Session(engine) as session:
        yield session
    engine.dispose()

def add_event(db, account, category="ai_security", metadata=None):
    row = SecurityEvent(account_id=account, category=category,
        metadata_json=metadata or {"operation": "document_format", "status": "denied"})
    db.add(row)
    db.commit()
    return row

def test_dry_run_and_disabled(db, monkeypatch):
    row = add_event(db, uuid4())
    monkeypatch.setattr(worker.settings, "workspace_security_alerts_enabled", False)
    assert worker.run_cycle(db)["eligible"] == 1
    assert not row.notification_processed
    worker._send_email.assert_not_called()
    with pytest.raises(RuntimeError):
        worker.run_cycle(db, dry_run=False)

def test_tenant_scoped_delivery_and_cooldown(db):
    a, b, u, v = uuid4(), uuid4(), uuid4(), uuid4()
    add_event(db, a)
    add_event(db, a)
    add_event(db, b)
    worker.logsbee_client.get_security_admins.side_effect = lambda account: (
        [(u, "admin-a@example.com")] if account == a else [(v, "admin-b@example.com")])
    result = worker.run_cycle(db, dry_run=False)
    assert result["sent"] == 2
    assert result["skipped"] == 1
    assert {call.args[0] for call in worker._send_email.call_args_list} == {
        "admin-a@example.com", "admin-b@example.com"}
    assert worker.run_cycle(db, dry_run=False)["sent"] == 0
    assert len(db.scalars(select(WorkspaceSecurityDelivery)).all()) == 2

def test_revoked_admin_not_notified(db):
    a, u = uuid4(), uuid4()
    add_event(db, a)
    worker.logsbee_client.get_security_admins.side_effect = [[(u, "admin@example.com")], []]
    assert worker.run_cycle(db, dry_run=False)["skipped"] == 1
    worker._send_email.assert_not_called()

def test_identity_failure_retries_without_duplicate(db):
    a, u = uuid4(), uuid4()
    add_event(db, a)
    recipients = [(u, "admin@example.com")]
    worker.logsbee_client.get_security_admins.side_effect = [recipients, RuntimeError("private")]
    assert worker.run_cycle(db, dry_run=False)["failed"] == 1
    delivery = db.scalar(select(WorkspaceSecurityDelivery))
    assert delivery.status == "pending"
    assert delivery.attempts == 1
    delivery.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    worker.logsbee_client.get_security_admins.side_effect = None
    worker.logsbee_client.get_security_admins.return_value = recipients
    assert worker.run_cycle(db, dry_run=False)["sent"] == 1
    worker._send_email.assert_called_once()

def test_uncertain_delivery_never_automatically_repeated(db):
    a, u = uuid4(), uuid4()
    add_event(db, a)
    worker.logsbee_client.get_security_admins.return_value = [(u, "admin@example.com")]
    worker._send_email.side_effect = RuntimeError("private")
    assert worker.run_cycle(db, dry_run=False)["failed"] == 1
    assert db.scalar(select(WorkspaceSecurityDelivery)).status == "uncertain"
    worker.run_cycle(db, dry_run=False)
    worker._send_email.assert_called_once()

@pytest.mark.parametrize("category, metadata, expected", [
    ("ai_security", {"operation": "policy_update", "status": "enabled"}, True),
    ("ai_security", {"operation": "policy_update", "status": "disabled"}, True),
    ("ai_security", {"operation": "document_format", "status": "allowed"}, False),
    ("document_export", {"operation": "pdf", "outcome": "denied"}, True),
    ("document_export", {"operation": "docx", "outcome": "authorized"}, False),
])
def test_alert_classification(category, metadata, expected):
    assert bool(worker.alert_kind(category, metadata)) is expected


def test_pending_delivery_is_cancelled_after_admin_removal(db):
    a, u = uuid4(), uuid4()
    row = add_event(db, a)
    recipients = [(u, "admin@example.com")]
    worker.logsbee_client.get_security_admins.side_effect = [recipients, RuntimeError("identity unavailable")]
    assert worker.run_cycle(db, dry_run=False)["failed"] == 1
    delivery = db.scalar(select(WorkspaceSecurityDelivery))
    assert delivery.status == "pending"
    worker.logsbee_client.get_security_admins.side_effect = None
    worker.logsbee_client.get_security_admins.return_value = []
    assert worker.run_cycle(db, dry_run=False)["skipped"] == 1
    assert delivery.status == "skipped"
    assert row.notification_processed
    worker._send_email.assert_not_called()
    worker.logsbee_client.get_security_admins.return_value = recipients
    assert worker.run_cycle(db, dry_run=False)["sent"] == 0
    worker._send_email.assert_not_called()
