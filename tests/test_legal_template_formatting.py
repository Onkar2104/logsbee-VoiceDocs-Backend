from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.routes import legal_templates as routes
from app.schemas.legal_template import TemplateFormatRequest
from app.services.legal_template_formatting import format_template_content, DocumentFormattingService


@pytest.mark.parametrize("label", ["Applicant name:", "अर्जदाराचे नाव:", "आवेदक का नाम:"])
def test_format_preserves_multilingual_wording(monkeypatch, label):
    formatted = f"<p><strong>{label}</strong></p>"
    provider = Mock(return_value=({}, formatted))
    monkeypatch.setattr(DocumentFormattingService, "format_transcript", provider)
    consent = Mock()
    assert format_template_content(f"<p>{label}</p>", consent_check=consent) == formatted
    provider.assert_called_once_with(label, document_mode="format", template_improvement=True, consent_check=consent)


@pytest.mark.parametrize("html", ["<p></p>", "<script>bad</script>", "<p>{{client.full_name}}</p>"])
def test_invalid_source_never_calls_provider(monkeypatch, html):
    provider = Mock()
    monkeypatch.setattr(DocumentFormattingService, "format_transcript", provider)
    with pytest.raises(HTTPException) as exc:
        format_template_content(html)
    assert exc.value.status_code == 422
    provider.assert_not_called()


@pytest.mark.parametrize("output", ["<p>Name: John</p>", "<p>Address:</p>", "<script>Name:</script>"])
def test_invalid_formatted_output(monkeypatch, output):
    monkeypatch.setattr(DocumentFormattingService, "format_transcript", Mock(return_value=({}, output)))
    with pytest.raises(HTTPException) as exc:
        format_template_content("<p>Name:</p>")
    assert exc.value.status_code == 502


def test_provider_failure(monkeypatch):
    monkeypatch.setattr(DocumentFormattingService, "format_transcript", Mock(side_effect=HTTPException(503)))
    with pytest.raises(HTTPException) as exc:
        format_template_content("<p>Name:</p>")
    assert exc.value.status_code == 503


@pytest.mark.parametrize("status", [403, 404])
def test_permission_failure(monkeypatch, status):
    monkeypatch.setattr(routes.Repository, "get_managed", Mock(side_effect=HTTPException(status)))
    formatter = Mock()
    monkeypatch.setattr(routes, "format_template_content", formatter)
    with pytest.raises(HTTPException) as exc:
        routes.format_template(uuid4(), TemplateFormatRequest(original_content_html="<p>Name:</p>"), db=Mock(), user=Mock())
    assert exc.value.status_code == status
    formatter.assert_not_called()


def test_archived_template(monkeypatch):
    monkeypatch.setattr(routes.Repository, "get_managed", Mock(return_value=SimpleNamespace(status="archived")))
    formatter = Mock()
    monkeypatch.setattr(routes, "format_template_content", formatter)
    with pytest.raises(HTTPException) as exc:
        routes.format_template(uuid4(), TemplateFormatRequest(original_content_html="<p>Name:</p>"), db=Mock(), user=Mock())
    assert exc.value.status_code == 409
    formatter.assert_not_called()


def test_format_route_does_not_persist(monkeypatch):
    account = uuid4()
    monkeypatch.setattr(routes.Repository, "get_managed", Mock(return_value=SimpleNamespace(status="draft", account_id=account)))
    db = Mock()
    db.scalar.return_value = True
    def format_content(html, *, consent_check):
        db.rollback.assert_called_once()
        consent_check()
        assert db.scalar.call_count == 2
        return html
    monkeypatch.setattr(routes, "format_template_content", format_content)
    html = "<p>Name:</p>"
    assert routes.format_template(uuid4(), TemplateFormatRequest(original_content_html=html), db=db, user=Mock()) == {"formatted_content_html": html}
    db.commit.assert_not_called()
    db.add.assert_not_called()


def test_format_request_rejects_extra_fields():
    with pytest.raises(ValueError):
        TemplateFormatRequest(original_content_html="<p>Name:</p>", activated=True)


def test_format_route_denies_explicit_opt_out(monkeypatch):
    monkeypatch.setattr(routes.Repository, "get_managed", Mock(return_value=SimpleNamespace(status="draft", account_id=uuid4())))
    db = Mock()
    db.scalar.return_value = False
    formatter = Mock()
    monkeypatch.setattr(routes, "format_template_content", formatter)
    with pytest.raises(HTTPException) as exc:
        routes.format_template(uuid4(), TemplateFormatRequest(original_content_html="<p>Name:</p>"), db=db, user=Mock())
    assert exc.value.status_code == 403
    formatter.assert_not_called()
    db.commit.assert_not_called()
