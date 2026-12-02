from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi import HTTPException

from app.services import document_formatting_service as formatting
from app.services import legal_template_analysis as analysis
from app.services import legal_template_translation as translation


def deny():
    raise HTTPException(403, "External AI processing requires organization consent.")


@pytest.fixture(autouse=True)
def provider_key(monkeypatch):
    monkeypatch.setattr(formatting.settings, "gemini_api_key", "test-only-key")


def test_formatting_denial_prevents_provider_request(monkeypatch):
    post = Mock()
    monkeypatch.setattr(formatting.httpx, "post", post)
    with pytest.raises(HTTPException) as exc:
        formatting.DocumentFormattingService.format_transcript(
            "Confidential document", consent_check=deny)
    assert exc.value.status_code == 403
    post.assert_not_called()


def test_formatting_revocation_stops_retry(monkeypatch):
    post = Mock(side_effect=httpx.ReadTimeout("simulated"))
    monkeypatch.setattr(formatting.httpx, "post", post)
    monkeypatch.setattr(formatting.time, "sleep", lambda _: None)
    consent = Mock(side_effect=[None, HTTPException(403, "Consent revoked")])
    with pytest.raises(HTTPException) as exc:
        formatting.DocumentFormattingService.format_transcript(
            "Confidential document", consent_check=consent)
    assert exc.value.status_code == 403
    assert post.call_count == 1
    assert consent.call_count == 2


def test_template_analysis_denial_prevents_provider_request(monkeypatch):
    post = Mock()
    monkeypatch.setattr(analysis.httpx, "post", post)
    with pytest.raises(HTTPException) as exc:
        analysis.analyze_template("<p>Applicant:</p>", "en", consent_check=deny)
    assert exc.value.status_code == 403
    post.assert_not_called()


def test_template_analysis_revocation_stops_fallback(monkeypatch):
    post = Mock(side_effect=httpx.ReadTimeout("simulated"))
    monkeypatch.setattr(analysis.httpx, "post", post)
    monkeypatch.setattr(analysis.time, "sleep", lambda _: None)
    consent = Mock(side_effect=[None, HTTPException(403, "Consent revoked")])
    with pytest.raises(HTTPException) as exc:
        analysis.analyze_template("<p>Applicant:</p>", "en", consent_check=consent)
    assert exc.value.status_code == 403
    assert post.call_count == 1
    assert consent.call_count == 2


def test_translation_denial_prevents_provider_request(monkeypatch):
    post = Mock()
    monkeypatch.setattr(translation.httpx, "post", post)
    source = SimpleNamespace(content_html="<p>Applicant:</p>", field_schema={})
    with pytest.raises(HTTPException) as exc:
        translation.LegalTemplateTranslation._translate(source, "mr", consent_check=deny)
    assert exc.value.status_code == 403
    post.assert_not_called()
