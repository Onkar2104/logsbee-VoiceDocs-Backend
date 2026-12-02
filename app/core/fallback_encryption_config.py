"""Configuration boundary for fallback encryption; never store keys in the DB."""
from uuid import UUID

from app.core.content_encryption import ContentEncryption


def configured_cipher(settings):
    """Return a cipher for staged writes, or None while encryption is disabled.

    Encrypted reads must use configured_read_cipher even if writes are disabled.
    """
    if not settings.fallback_content_encryption_enabled:
        return None
    return configured_read_cipher(settings)


def configured_read_cipher(settings):
    return ContentEncryption.from_config(
        settings.fallback_content_encryption_keys,
        settings.fallback_content_encryption_active_key,
    )


def record_context(table: str, record_id: UUID, field: str) -> bytes:
    """Bind a payload to its immutable record and column identity."""
    if not table.isidentifier() or not field.isidentifier():
        raise ValueError("Invalid fallback record context")
    return f"{table}:{UUID(str(record_id))}:{field}".encode("ascii")
