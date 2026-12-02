"""Use disposable SQLite only; never connect to configured application database."""
from uuid import uuid4
from unittest.mock import Mock
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.models.security_event import SecurityEvent
from app.services.workspace_security_events import sanitized, persist_event

def test_metadata_allowlist():
    account, actor = uuid4(), uuid4()
    result = sanitized({"event": "ai_security", "account_id": account,
                        "actor_id": actor, "operation": "document_format",
                        "status": "denied", "prompt": "private", "token": "private"})
    assert result == ("ai_security", account, {
        "operation": "document_format", "status": "denied", "actor_id": str(actor)})
    assert sanitized({"event": "ai_security", "account_id": "invalid"}) is None
    assert sanitized({"event": "document_export", "account_id": account,
                      "operation": "private", "outcome": "denied"}) is None

def test_persist_isolated_metadata(monkeypatch):
    from app.core.config import settings
    from app.db import session
    from app.services.ai_security_audit import emit_ai_event
    from app.services.document_export_policy import audit_export
    engine = create_engine("sqlite://")
    SecurityEvent.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(session, "SessionLocal", factory)
    monkeypatch.setattr(settings, "workspace_security_events_enabled", True)
    a, b, actor, doc = uuid4(), uuid4(), uuid4(), uuid4()
    emit_ai_event("document_format", "denied", account_id=a, actor_id=actor)
    audit_export("pdf", "denied", doc, Mock(id=actor, account_id=b))
    with factory() as db:
        rows = db.scalars(select(SecurityEvent).where(SecurityEvent.account_id == a)).all()
        assert len(rows) == 1 and rows[0].metadata_json["status"] == "denied"
        rows = db.scalars(select(SecurityEvent).where(SecurityEvent.account_id == b)).all()
        assert len(rows) == 1 and rows[0].metadata_json["document_id"] == str(doc)
    engine.dispose()

def test_disabled_and_unavailable_sink(monkeypatch):
    from app.core.config import settings
    from app.db import session
    factory = Mock(side_effect=RuntimeError("private connection details"))
    monkeypatch.setattr(session, "SessionLocal", factory)
    payload = {"event": "document_export", "account_id": uuid4(),
               "operation": "docx", "outcome": "denied"}
    monkeypatch.setattr(settings, "workspace_security_events_enabled", False)
    persist_event(payload)
    factory.assert_not_called()
    monkeypatch.setattr(settings, "workspace_security_events_enabled", True)
    persist_event(payload)
    factory.assert_called_once()


def test_admin_activity_is_scoped_and_paginated(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from fastapi import Response, HTTPException
    import pytest
    from app.core.config import settings
    from app.api.routes.workspace_security import list_security_activity
    engine = create_engine("sqlite://")
    SecurityEvent.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(settings, "workspace_security_events_enabled", True)
    monkeypatch.setattr(settings, "workspace_security_retention_days", 90)
    a, b = uuid4(), uuid4()
    def member(account, role):
        return SimpleNamespace(id=str(uuid4()), account_id=str(account),
            is_email_verified=True,
            account=SimpleNamespace(id=str(account), is_active=True, is_deleted=False),
            role=SimpleNamespace(name=role, is_system_role=True))
    with factory() as db:
        for _ in range(11):
            db.add(SecurityEvent(account_id=a, category="ai_security", metadata_json={"status": "denied"}))
        db.add(SecurityEvent(account_id=b, category="document_export", metadata_json={"outcome": "denied"}))
        db.add(SecurityEvent(account_id=a, category="ai_security", metadata_json={},
            created_at=datetime.now(timezone.utc)-timedelta(days=91)))
        db.commit()
        response = Response()
        result = list_security_activity(response, 1, None, db, member(a, "admin"))
        assert len(result["items"]) == 10
        assert result["pagination"]["total_records"] == 11
        assert response.headers["cache-control"] == "no-store"
        assert len(list_security_activity(Response(), 2, None, db, member(a, "admin"))["items"]) == 1
        assert list_security_activity(Response(), 1, "document_export", db, member(a, "admin"))["items"] == []
        assert len(list_security_activity(Response(), 1, None, db, member(b, "admin"))["items"]) == 1
        with pytest.raises(HTTPException) as exc:
            list_security_activity(Response(), 1, None, db, member(a, "user"))
        assert exc.value.status_code == 403
    engine.dispose()


def test_retention_dry_run_disabled_and_apply(monkeypatch):
    from datetime import datetime, timedelta, timezone
    import pytest
    from app.core.config import settings
    from app.services.workspace_security_retention import cleanup_security_events
    engine = create_engine("sqlite://")
    SecurityEvent.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(settings, "workspace_security_retention_days", 90)
    monkeypatch.setattr(settings, "workspace_security_cleanup_enabled", False)
    with factory() as db:
        for age in (91, 89):
            db.add(SecurityEvent(account_id=uuid4(), category="ai_security",
                metadata_json={}, created_at=datetime.now(timezone.utc)-timedelta(days=age)))
        db.commit()
        assert cleanup_security_events(db) == {"dry_run": True, "eligible": 1}
        with pytest.raises(RuntimeError):
            cleanup_security_events(db, dry_run=False)
        monkeypatch.setattr(settings, "workspace_security_cleanup_enabled", True)
        assert cleanup_security_events(db, dry_run=False)["deleted"] == 1
        assert cleanup_security_events(db, dry_run=False)["deleted"] == 0
        assert len(db.scalars(select(SecurityEvent)).all()) == 1
    engine.dispose()
