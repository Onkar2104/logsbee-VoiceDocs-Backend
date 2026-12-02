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
