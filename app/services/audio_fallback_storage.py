"""Read and protect owner-scoped recording fallback fields."""
from app.core.config import settings
from app.services.fallback_payload_codec import read_field
from app.services.fallback_row_storage import write_payload

TABLE = "audio_recordings"


def audio_field(item, field):
    envelope = getattr(item, field + "_encrypted", None)
    if envelope is None:
        return getattr(item, field)
    return read_field(settings, TABLE, item.id, field,
                      plaintext=None, envelope=envelope)


def protect_audio(item):
    if settings.fallback_content_encryption_enabled:
        write_payload(settings, item, TABLE, {
            "file_data": item.file_data, "transcript": item.transcript,
        })


def clear_audio_field(item, field):
    if field not in ("file_data", "transcript"):
        raise ValueError("Unsupported audio field")
    setattr(item, field, None)
    setattr(item, field + "_encrypted", None)
