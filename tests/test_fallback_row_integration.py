import base64
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidTag

from app.core.config import settings
from app.services.fallback_row_storage import read_payload, write_payload
from app.services.document_fallback_storage import read_document_payload
from app.services.template_content_storage import TemplateContentStorage


@pytest.fixture
def encryption(monkeypatch):
    monkeypatch.setattr(settings, "fallback_content_encryption_enabled", True)
    monkeypatch.setattr(settings, "fallback_content_encryption_keys",
                        json.dumps({"test": base64.b64encode(b"x" * 32).decode()}))
    monkeypatch.setattr(settings, "fallback_content_encryption_active_key", "test")
    return settings


@pytest.mark.parametrize("table,values", [
    ("documents", {"content": "गोपनीय", "template_values_snapshot": '{"name":"Example"}'}),
    ("document_format_versions", {"content_json": {"blocks": []},
        "content_html": "<p>private</p>", "legal_metadata": {"source": "manual_save"}}),
    ("audio_recordings", {"file_data": bytes(range(256)), "transcript": "नमस्कार"}),
    ("legal_template_versions", {"content_html": "<p>private</p>",
        "original_content_html": "original", "formatted_content_html": "formatted"}),
])
def test_enabled_row_roundtrip(encryption, table, values):
    row = SimpleNamespace(id=uuid4(), **values,
                          **{field + "_encrypted": None for field in values})
    write_payload(encryption, row, table, values)
    for field in values:
        assert getattr(row, field + "_encrypted").startswith("v1:test:")
        assert getattr(row, field) in (None, "", {})
    assert read_payload(encryption, row, table) == values


def test_disabled_write_cannot_replace_encrypted_document(encryption, monkeypatch):
    row = SimpleNamespace(id=uuid4(), content="secret", content_encrypted=None,
                          template_values_snapshot=None, template_values_snapshot_encrypted=None)
    write_payload(encryption, row, "documents", {"content": "secret"})
    envelope = row.content_encrypted
    monkeypatch.setattr(settings, "fallback_content_encryption_enabled", False)
    with pytest.raises(RuntimeError):
        write_payload(settings, row, "documents", {"content": "replacement"})
    assert row.content_encrypted == envelope
    assert read_document_payload(settings, row)["content"] == "secret"


def test_failed_multifield_write_preserves_original(encryption):
    row = SimpleNamespace(id=uuid4(), content="old", content_encrypted=None,
                          template_values_snapshot=None, template_values_snapshot_encrypted=None)
    with pytest.raises(TypeError):
        write_payload(encryption, row, "documents",
                      {"content": "new", "template_values_snapshot": 123})
    assert row.content == "old"
    assert row.content_encrypted is None


def test_wrong_record_identity_rejected(encryption):
    row = SimpleNamespace(id=uuid4(), content="secret", content_encrypted=None,
                          template_values_snapshot=None, template_values_snapshot_encrypted=None)
    write_payload(encryption, row, "documents", {"content": "secret"})
    row.id = uuid4()
    with pytest.raises(InvalidTag):
        read_document_payload(encryption, row)


def test_template_reopen_protects_unchanged_source(encryption):
    template = SimpleNamespace(template_scope="custom")
    values = {"content_html": "active", "original_content_html": "source",
              "formatted_content_html": "formatted"}
    version = SimpleNamespace(id=uuid4(), fallback_created_at=object(),
                              canonical_content_sha256="old", content_expired_at=None,
                              **values, **{field + "_encrypted": None for field in values})
    TemplateContentStorage.protect_write(template, version, values)
    TemplateContentStorage.reopen_for_write(None, template, version)
    TemplateContentStorage.protect_write(template, version, {"content_html": "updated"})
    assert TemplateContentStorage.local_payload(version) == {**values, "content_html": "updated"}
    assert version.canonical_content_sha256 is None
    for field in values:
        assert getattr(version, field) == ""
        assert getattr(version, field + "_encrypted")
