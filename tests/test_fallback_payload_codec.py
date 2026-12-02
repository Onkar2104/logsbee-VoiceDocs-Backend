import base64
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidTag

from app.services.fallback_payload_codec import encrypt_field, read_field


def config(enabled=True):
    return SimpleNamespace(
        fallback_content_encryption_enabled=enabled,
        fallback_content_encryption_keys=json.dumps({
            "test": base64.b64encode(b"x" * 32).decode()
        }),
        fallback_content_encryption_active_key="test",
    )


@pytest.mark.parametrize("table,field,value", [
    ("documents", "content", "मराठी content"),
    ("documents", "template_values_snapshot", '{"name":"Example"}'),
    ("document_format_versions", "content_json", {"blocks": ["example"]}),
    ("document_format_versions", "legal_metadata", {}),
    ("audio_recordings", "file_data", bytes(range(256))),
    ("audio_recordings", "transcript", ""),
    ("legal_template_versions", "content_html", "<p>Example</p>"),
    ("legal_template_versions", "formatted_content_html", None),
])
def test_roundtrip(table, field, value):
    rid = uuid4()
    encrypted = encrypt_field(config(), table, rid, field, value)
    assert read_field(config(False), table, rid, field,
                      plaintext=None, envelope=encrypted) == value


def test_legacy_read_and_disabled_write():
    rid = uuid4()
    assert read_field(config(False), "documents", rid, "content",
                      plaintext="legacy", envelope=None) == "legacy"
    with pytest.raises(RuntimeError):
        encrypt_field(config(False), "documents", rid, "content", "legacy")


def test_encrypted_read_never_downgrades():
    rid = uuid4()
    envelope = encrypt_field(config(), "documents", rid, "content", "secret")
    for table, record, field in [
        ("documents", uuid4(), "content"),
        ("documents", rid, "template_values_snapshot"),
    ]:
        with pytest.raises(InvalidTag):
            read_field(config(), table, record, field,
                       plaintext="legacy", envelope=envelope)
    with pytest.raises(ValueError):
        read_field(config(), "documents", rid, "content",
                   plaintext="legacy", envelope="invalid")


def test_invalid_type_and_missing_key_fail_closed():
    rid = uuid4()
    with pytest.raises(TypeError):
        encrypt_field(config(), "audio_recordings", rid, "file_data", "text")
    settings = config()
    settings.fallback_content_encryption_keys = ""
    with pytest.raises(ValueError):
        encrypt_field(settings, "documents", rid, "content", "secret")
