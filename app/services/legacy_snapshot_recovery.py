"""Upgrade legacy canonical documents that still retain case snapshots locally."""
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select

from app.models.document import Document
from app.core.config import settings
from app.services.document_fallback_storage import read_document_payload, write_document_payload
from app.services.drive_content_storage import DriveContentStorage


def recover_legacy_snapshot(db, document_id, owner_id):
    """Verify the old payload, stage a complete replacement, and preserve local copies.

    Call from the non-destructive migration command. Never delete old Drive files.
    """
    row = db.get(Document, document_id)
    if (row is None or row.owner_user_id != owner_id or row.is_deleted
            or row.content_expired_at is not None or row.fallback_created_at is not None
            or (row.template_values_snapshot is None and getattr(row, "template_values_snapshot_encrypted", None) is None)
            or row.content != "" or getattr(row, "content_encrypted", None) is not None
            or not row.canonical_drive_file_id or not row.canonical_content_sha256):
        return False
    old_id, old_digest = row.canonical_drive_file_id, row.canonical_content_sha256
    snapshot = read_document_payload(settings, row)["template_values_snapshot"]
    db.rollback()
    old = DriveContentStorage.download(db, owner_id, old_id, old_digest)
    if (not isinstance(old, dict) or old.get("schema_version") != 1
            or not isinstance(old.get("content"), str)):
        raise HTTPException(502, "Invalid legacy document payload.")
    if "template_values_snapshot" in old and old["template_values_snapshot"] != snapshot:
        raise HTTPException(409, "Legacy snapshot differs from the external copy; manual review required.")
    payload = {"schema_version": 1, "content": old["content"], "template_values_snapshot": snapshot}
    remote = DriveContentStorage.upload(db, owner_id, document_id, payload)
    if DriveContentStorage.download(db, owner_id, remote["file_id"], remote["sha256"]) != payload:
        db.rollback()
        return False
    current = db.scalar(select(Document).where(Document.id == document_id)
                        .with_for_update().execution_options(populate_existing=True))
    if (current is None or current.owner_user_id != owner_id or current.is_deleted
            or current.content_expired_at is not None or current.fallback_created_at is not None
            or current.content != "" or getattr(current, "content_encrypted", None) is not None
            or read_document_payload(settings, current)["template_values_snapshot"] != snapshot
            or current.canonical_drive_file_id != old_id
            or current.canonical_content_sha256 != old_digest):
        db.rollback()
        return False
    if settings.fallback_content_encryption_enabled or getattr(current, "template_values_snapshot_encrypted", None) is not None:
        write_document_payload(settings, current, content=payload["content"], template_values_snapshot=snapshot)
    else:
        current.content = payload["content"]
    current.fallback_created_at = datetime.now(timezone.utc)
    current.canonical_drive_file_id = remote["file_id"]
    current.canonical_content_sha256 = remote["sha256"]
    db.commit()
    return True
