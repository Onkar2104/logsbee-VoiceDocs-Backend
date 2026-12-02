"""Resolve formatted version fields without mutating ORM state."""
from app.core.config import settings
from app.services.fallback_payload_codec import read_field
from app.services.fallback_row_storage import write_payload

TABLE = "document_format_versions"
FIELDS = ("content_json", "content_html", "legal_metadata")


def read_version(version):
    result = {}
    for field in FIELDS:
        envelope = getattr(version, field + "_encrypted", None)
        if envelope is None:
            result[field] = (getattr(version, field, None)
                             if field == "legal_metadata" else getattr(version, field))
        else:
            result[field] = read_field(settings, TABLE, version.id, field,
                                       plaintext=None, envelope=envelope)
    return result


def protect_version(version):
    """Call before flushing new or replaced content, with an assigned UUID."""
    if settings.fallback_content_encryption_enabled:
        write_payload(settings, version, TABLE, {
            field: getattr(version, field) for field in FIELDS
        })
    elif any(getattr(version, field + "_encrypted", None) is not None
             for field in FIELDS):
        raise RuntimeError("Cannot replace encrypted version with plaintext")
