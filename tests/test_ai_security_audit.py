import json
import logging
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

from app.services.ai_security_audit import AuditedConsent, audited_post, emit_ai_event


def events(caplog):
    return [json.loads(record.getMessage()) for record in caplog.records
            if record.name == "docsbee.security.ai"]


def test_allowed_request_audits_metadata_only(caplog):
    caplog.set_level(logging.INFO, logger="docsbee.security.ai")
    account, actor = uuid4(), uuid4()
    consent = AuditedConsent(Mock(), "document_format", account, actor)
    post = Mock(return_value=httpx.Response(200, json={"secret": "private-response"}))
    audited_post(post, consent, "gemini-3.8-flash", "https://example.invalid",
                 json={"prompt": "private-document"}, headers={"key": "private-key"})
    result = events(caplog)
    assert [e["status"] for e in result] == ["allowed", "submitted", "response"]
    assert all(e["account_id"] == str(account) and e["actor_id"] == str(actor) for e in result)
    assert result[-1]["http_status"] == 200
    assert result[-1]["duration_ms"] >= 0
    assert "private-" not in caplog.text


def test_denied_consent_never_submits(caplog):
    caplog.set_level(logging.INFO, logger="docsbee.security.ai")
    consent = AuditedConsent(Mock(side_effect=HTTPException(403, "private-detail")),
                             "template_analysis", uuid4(), uuid4())
    post = Mock()
    with pytest.raises(HTTPException):
        audited_post(post, consent, "gemini-3.8-flash", "https://example.invalid")
    post.assert_not_called()
    assert [e["status"] for e in events(caplog)] == ["denied"]
    assert "private-detail" not in caplog.text


def test_transport_failure_does_not_log_exception_message(caplog):
    caplog.set_level(logging.INFO, logger="docsbee.security.ai")
    consent = AuditedConsent(Mock(), "system_translation", uuid4(), uuid4())
    post = Mock(side_effect=httpx.ReadTimeout("private-exception"))
    with pytest.raises(httpx.ReadTimeout):
        audited_post(post, consent, "gemini-3.8-flash", "https://example.invalid")
    assert [e["status"] for e in events(caplog)] == ["allowed", "submitted", "failed"]
    assert "private-exception" not in caplog.text


def test_untrusted_metadata_is_not_logged(caplog):
    caplog.set_level(logging.INFO, logger="docsbee.security.ai")
    emit_ai_event("document_format", "failed", account_id="private-account",
                  actor_id="private-actor", model="private-model",
                  http_status="private-status", duration_ms="private-duration")
    event = events(caplog)[0]
    assert all(event[k] is None for k in ("account_id", "actor_id", "model", "http_status", "duration_ms"))
    assert "private-" not in caplog.text


@pytest.mark.parametrize("callback", [None, False, "not-a-callback"])
def test_missing_authorization_blocks_provider(callback):
    post = Mock()
    with pytest.raises(HTTPException) as exc:
        audited_post(post, callback, "gemini-3.8-flash", "https://example.invalid")
    assert exc.value.status_code == 403
    post.assert_not_called()


@pytest.mark.parametrize("source", ["default_enabled", "admin_enabled"])
def test_audit_distinguishes_default_and_admin_policy(caplog, source):
    caplog.set_level(logging.INFO, logger="docsbee.security.ai")
    consent = AuditedConsent(Mock(return_value=source), "document_format", uuid4(), uuid4())
    consent()
    assert events(caplog)[0]["policy_source"] == source
