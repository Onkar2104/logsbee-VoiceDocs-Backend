"""Explicit row adapter; callers must hold row locks for persistent changes.

Do not activate encrypted writes until all readers, search, backup and
retention workers have been integrated. This adapter never commits.
"""
from app.services.fallback_payload_codec import FIELD_TYPES, encrypt_field, read_field


def read_payload(settings, row, table, fields=None):
    selected = tuple(FIELD_TYPES[table] if fields is None else fields)
    return {field: read_field(
        settings, table, row.id, field,
        plaintext=getattr(row, field),
        envelope=getattr(row, field + "_encrypted"),
    ) for field in selected}


def write_payload(settings, row, table, values):
    """Prepare and verify all envelopes before changing any ORM attributes."""
    if not set(values).issubset(FIELD_TYPES[table]):
        raise ValueError("Unsupported fallback content field")
    enabled = settings.fallback_content_encryption_enabled
    staged = {}
    for field, value in values.items():
        existing = getattr(row, field + "_encrypted")
        if not enabled and existing is not None:
            raise RuntimeError("Cannot replace encrypted content with plaintext")
        if enabled:
            envelope = encrypt_field(settings, table, row.id, field, value)
            if read_field(settings, table, row.id, field,
                          plaintext=None, envelope=envelope) != value:
                raise ValueError("Fallback encryption verification failed")
            # Non-null legacy columns require empty placeholders.
            placeholder = {
                ("documents", "content"): "",
                ("document_format_versions", "content_json"): {},
                ("document_format_versions", "content_html"): "",
                ("legal_template_versions", "content_html"): "",
            }.get((table, field))
            # Existing template constraints require non-null evidence fields.
            if table == "legal_template_versions" and field in (
                "original_content_html", "formatted_content_html"
            ) and value is not None:
                placeholder = ""
            staged[field] = (placeholder, envelope)
        else:
            staged[field] = (value, None)
    for field, (plaintext, envelope) in staged.items():
        setattr(row, field, plaintext)
        setattr(row, field + "_encrypted", envelope)


def has_mixed_plaintext(row, table, fields):
    """Conservatively protect unexpected plaintext beside any encrypted field."""
    for field in fields:
        if getattr(row, field + "_encrypted", None) is None:
            continue
        value = getattr(row, field)
        if value is None:
            continue
        if (table, field) in {
            ("documents", "content"),
            ("document_format_versions", "content_html"),
            ("legal_template_versions", "content_html"),
            ("legal_template_versions", "original_content_html"),
            ("legal_template_versions", "formatted_content_html"),
        } and value == "":
            continue
        if (table, field) == ("document_format_versions", "content_json") and value == {}:
            continue
        return True
    return False
