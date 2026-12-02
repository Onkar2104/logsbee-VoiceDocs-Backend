"""Typed fallback payload codec for explicit encrypted database sidecars.

The caller must store the envelope separately from legacy plaintext and clear
plaintext only in the same transaction as a verified encrypted write.
"""
import json

from app.core.fallback_encryption_config import (
    configured_cipher, configured_read_cipher, record_context,
)


FIELD_TYPES = {
    "documents": {"content": str, "template_values_snapshot": str},
    "document_format_versions": {
        "content_json": dict, "content_html": str, "legal_metadata": dict,
    },
    "audio_recordings": {"file_data": bytes, "transcript": str},
    "legal_template_versions": {
        "content_html": str, "original_content_html": str,
        "formatted_content_html": str,
    },
}


def _field_type(table, field):
    try:
        return FIELD_TYPES[table][field]
    except KeyError:
        raise ValueError("Unsupported fallback content field") from None


def _encode(value, expected):
    if not isinstance(value, expected):
        raise TypeError("Unexpected fallback content type")
    if expected is bytes:
        return value
    if expected is str:
        return value.encode("utf-8")
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def encrypt_field(settings, table, record_id, field, value):
    expected = _field_type(table, field)
    if value is None:
        return None
    cipher = configured_cipher(settings)
    if cipher is None:
        raise RuntimeError("Fallback encryption writes are disabled")
    context = record_context(table, record_id, field)
    return cipher.encrypt(_encode(value, expected), context=context)


def read_field(settings, table, record_id, field, *, plaintext, envelope):
    """An explicit non-null sidecar always takes precedence; never downgrade."""
    expected = _field_type(table, field)
    if envelope is None:
        return plaintext
    raw = configured_read_cipher(settings).decrypt(
        envelope, context=record_context(table, record_id, field))
    if expected is bytes:
        return raw
    decoded = raw.decode("utf-8")
    if expected is str:
        return decoded
    value = json.loads(decoded)
    if not isinstance(value, expected):
        raise ValueError("Invalid encrypted fallback content type")
    return value
