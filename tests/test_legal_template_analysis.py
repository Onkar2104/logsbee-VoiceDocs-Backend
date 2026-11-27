"""Regression tests for reusable template analysis."""
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from app.services import legal_template_analysis as analysis
from app.services.legal_template_analysis_validation import compile_analysis
from app.services.legal_template_rendering import render_template


def plan(label, key="client.full_name", **kwargs):
    field = {"key": key, "label": label, "field_type": "text", "required": True}
    field.update(kwargs)
    return {"field_schema": {"schema_version": 1, "fields": [field]},
            "insertions": [{"node": 0, "offset": len(label), "key": key}]}


@pytest.mark.parametrize("label,name", [
    ("Name:", "Amit Patil"), ("नाव:", "अमोल पाटील"), ("नाम:", "अमित कुमार"),
])
def test_multilingual_analysis(label, name):
    result = compile_analysis(f"<p>{label}</p>", plan(label))
    rendered = render_template(**result, values={"client.full_name": name})
    assert label in rendered["content_html"]
    assert name in rendered["content_html"]
    assert rendered["ready_to_finalize"]


def test_formatting_preserved():
    result = compile_analysis(
        '<p style="text-align: center"><u>Name:</u></p><ol start="5"><li><p>Facts</p></li></ol>',
        plan("Name:"))
    rendered = render_template(**result, values={"client.full_name": "A & B"})
    assert 'style="text-align: center"' in rendered["content_html"]
    assert '<ol start="5">' in rendered["content_html"]
    assert '<u>' in rendered["content_html"]
    assert 'A &amp; B' in rendered["content_html"]


@pytest.mark.parametrize("html", [
    '<script>alert(1)</script><p>Name:</p>',
    '<p onclick="alert(1)">Name:</p>',
    '<p style="background:url(x)">Name:</p>',
    '<p style="text-align: center" style="text-align: left">Name:</p>',
    '<p>Name:</strong>',
])
def test_unsafe_html_rejected(html):
    with pytest.raises(ValueError):
        compile_analysis(html, plan("Name:"))


@pytest.mark.parametrize("change", [
    {"node": 99}, {"offset": 999}, {"offset": -1},
    {"key": "details.unknown"}, {"offset": True},
])
def test_invalid_insertions(change):
    data = plan("Name:")
    data["insertions"][0].update(change)
    with pytest.raises(ValueError):
        compile_analysis("<p>Name:</p>", data)


def test_duplicate_location():
    data = plan("Name:")
    data["insertions"].append(dict(data["insertions"][0]))
    with pytest.raises(ValueError):
        compile_analysis("<p>Name:</p>", data)


@pytest.mark.parametrize("data", [
    plan("Name:", sensitive=True),
    plan("Name:", key="details.aadhaar"),
    plan("Name:", field_type="date"),
])
def test_protected_or_invalid_fields(data):
    with pytest.raises(ValueError):
        compile_analysis("<p>Name:</p>", data)


def test_mocked_ai_success(monkeypatch):
    monkeypatch.setattr(analysis, "settings", SimpleNamespace(gemini_api_key="test"))
    def post(url, **kwargs):
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "candidates": [{"content": {"parts": [{"text": json.dumps(plan("Name:"))}]}}]})
    monkeypatch.setattr(analysis.httpx, "post", post)
    result = analysis.analyze_template("<p>Name:</p>", "en")
    assert "{{client.full_name}}" in result["content_html"]
    assert len(result["analysis_content_hash"]) == 64


@pytest.mark.parametrize("status,expected", [(429, 503), (500, 502)])
def test_ai_http_failure(monkeypatch, status, expected):
    monkeypatch.setattr(analysis, "settings", SimpleNamespace(gemini_api_key="test"))
    monkeypatch.setattr(analysis.httpx, "post", lambda url, **kw:
                        httpx.Response(status, request=httpx.Request("POST", url)))
    with pytest.raises(HTTPException) as exc:
        analysis.analyze_template("<p>Name:</p>", "en")
    assert exc.value.status_code == expected


def test_ai_timeout(monkeypatch):
    monkeypatch.setattr(analysis, "settings", SimpleNamespace(gemini_api_key="test"))
    def post(*args, **kwargs):
        raise httpx.ReadTimeout("timeout")
    monkeypatch.setattr(analysis.httpx, "post", post)
    with pytest.raises(HTTPException) as exc:
        analysis.analyze_template("<p>Name:</p>", "en")
    assert exc.value.status_code == 502


def test_ai_invalid_response(monkeypatch):
    monkeypatch.setattr(analysis, "settings", SimpleNamespace(gemini_api_key="test"))
    monkeypatch.setattr(analysis.httpx, "post", lambda url, **kw:
                        httpx.Response(200, request=httpx.Request("POST", url), json={}))
    with pytest.raises(HTTPException) as exc:
        analysis.analyze_template("<p>Name:</p>", "en")
    assert exc.value.status_code == 502


def test_missing_api_key(monkeypatch):
    monkeypatch.setattr(analysis, "settings", SimpleNamespace(gemini_api_key=""))
    with pytest.raises(HTTPException) as exc:
        analysis.analyze_template("<p>Name:</p>", "en")
    assert exc.value.status_code == 503


@pytest.mark.parametrize("failures", [1, 2, 3])
def test_ai_fallback_success(monkeypatch, failures):
    monkeypatch.setattr(analysis, "settings", SimpleNamespace(gemini_api_key="test"))
    calls = []
    def post(url, **kwargs):
        calls.append(url)
        request = httpx.Request("POST", url)
        if len(calls) <= failures:
            return httpx.Response(503, request=request)
        return httpx.Response(200, request=request, json={
            "candidates": [{"content": {"parts": [{"text": json.dumps(plan("Name:"))}]}}]})
    monkeypatch.setattr(analysis.httpx, "post", post)
    result = analysis.analyze_template("<p>Name:</p>", "en")
    assert "{{client.full_name}}" in result["content_html"]
    expected = [analysis.GEMINI_MODEL, analysis.GEMINI_MODEL,
                "gemini-3.6-flash", "gemini-3.5-flash-lite"]
    assert len(calls) == failures + 1
    assert all(f"/{model}:generateContent" in url for model, url in zip(expected, calls))


@pytest.mark.parametrize("status,count,expected", [(503, 4, 503), (403, 1, 502)])
def test_ai_bounded_attempts(monkeypatch, status, count, expected):
    monkeypatch.setattr(analysis, "settings", SimpleNamespace(gemini_api_key="test"))
    calls = []
    def post(url, **kwargs):
        calls.append(url)
        return httpx.Response(status, request=httpx.Request("POST", url))
    monkeypatch.setattr(analysis.httpx, "post", post)
    with pytest.raises(HTTPException) as exc:
        analysis.analyze_template("<p>Name:</p>", "en")
    assert exc.value.status_code == expected
    assert len(calls) == count
