"""Lossless, owner-scoped audio transcript storage."""
import logging
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.core.config import settings
from app.models.google_drive import AudioRecording
from app.services.drive_content_storage import DriveContentStorage
from app.services.google_drive_service import GoogleDriveService

from app.services.audio_fallback_storage import audio_field, clear_audio_field

log = logging.getLogger(__name__)


def transcript_status(item):
    if item.transcript_expired_at is not None:
        return "expired"
    if audio_field(item, "transcript") is not None:
        return "backed_up" if item.transcript_drive_file_id and item.transcript_sha256 else "not_backed_up"
    return "backed_up" if item.transcript_drive_file_id and item.transcript_sha256 else "none"


def read_transcript(db, item):
    if item.transcript_expired_at is not None:
        raise HTTPException(410, "Recording transcript has expired.")
    if audio_field(item, "transcript") is not None:
        return audio_field(item, "transcript")
    if not item.transcript_drive_file_id:
        return None
    if not item.transcript_sha256:
        raise HTTPException(502, "Transcript storage metadata is incomplete.")
    payload = DriveContentStorage.download(db, item.user_id, item.transcript_drive_file_id,
                                          item.transcript_sha256)
    if (not isinstance(payload, dict) or payload.get("schema_version") != 1
            or not isinstance(payload.get("transcript"), str)):
        raise HTTPException(502, "Invalid recording transcript.")
    return payload["transcript"]


def backup_transcript(db, user_id, recording_id, *, clear=None):
    """Upload and read back text, then compare under a row lock before clearing."""
    owner_id = UUID(str(user_id))
    item = db.scalar(select(AudioRecording).where(
        AudioRecording.id == recording_id, AudioRecording.user_id == owner_id,
        AudioRecording.is_deleted.is_(False)))
    if item is None:
        raise HTTPException(404, "Recording not found.")
    if item.transcript_expired_at is not None:
        raise HTTPException(410, "Recording transcript has expired.")
    if audio_field(item, "transcript") is None:
        return transcript_status(item)
    if clear is None:
        clear = settings.verified_content_cleanup_enabled
    if clear and not settings.verified_content_cleanup_enabled:
        raise RuntimeError("Verified content cleanup disabled.")
    if item.transcript_fallback_created_at is None:
        item.transcript_fallback_created_at = datetime.now(timezone.utc)
        db.commit()
    snapshot = audio_field(item, "transcript")
    age = item.transcript_fallback_created_at
    payload = {"schema_version": 1, "transcript": snapshot}
    connection = GoogleDriveService.connection(db, str(owner_id))
    if connection is None:
        raise HTTPException(409, "Connect Google Drive to back up the transcript.")
    folder_id = connection.recordings_folder_id
    db.commit()
    remote = DriveContentStorage.upload(db, owner_id, f"{recording_id}-transcript", payload,
                                        folder_id=folder_id)
    if DriveContentStorage.download(db, owner_id, remote["file_id"], remote["sha256"]) != payload:
        raise HTTPException(502, "Transcript backup verification failed.")
    current = db.scalar(select(AudioRecording).where(
        AudioRecording.id == recording_id, AudioRecording.user_id == owner_id,
        AudioRecording.is_deleted.is_(False)
    ).with_for_update().execution_options(populate_existing=True))
    if (current is None or current.transcript_expired_at is not None
            or audio_field(current, "transcript") != snapshot or current.transcript_fallback_created_at != age):
        db.rollback()
        raise HTTPException(409, "Transcript changed during backup.")
    current.transcript_drive_file_id = remote["file_id"]
    current.transcript_sha256 = remote["sha256"]
    if clear:
        clear_audio_field(current, "transcript")
        current.transcript_fallback_created_at = None
    db.commit()
    return "backed_up"


def backup_transcript_best_effort(db, user_id, recording_id):
    """Audio has already been saved; failure must not trigger duplicate audio uploads."""
    try:
        return backup_transcript(db, user_id, recording_id)
    except Exception as exc:
        db.rollback()
        log.warning("Transcript backup deferred: error=%s", type(exc).__name__)
        return "not_backed_up"
