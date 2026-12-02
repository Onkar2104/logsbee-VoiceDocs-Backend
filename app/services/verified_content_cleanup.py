"""Remove only redundant fallback content after independently verifying Drive content."""
import logging

from sqlalchemy import select, func
from app.core.config import settings
from app.models.document import Document
from app.models.document_format_version import DocumentFormatVersion
from app.models.google_drive import GoogleDriveConnection
from app.services.drive_content_storage import DriveContentStorage
from app.services.fallback_row_storage import has_mixed_plaintext

log = logging.getLogger(__name__)

FIELDS = {Document: ("content", "template_values_snapshot"), DocumentFormatVersion: ("content_json", "content_html")}


def _content_payload(model, row):
    if model is Document:
        from app.services.document_fallback_storage import read_document_payload
        values = read_document_payload(settings, row)
    else:
        from app.services.formatted_fallback_storage import read_version
        values = read_version(row)
    return {key: values[key] for key in FIELDS[model]}


def clear_verified(db, model, row_id, owner_id, *, dry_run=True):
    if model not in FIELDS:
        raise ValueError("Unsupported cleanup resource.")
    if not dry_run and not settings.verified_content_cleanup_enabled:
        raise RuntimeError("Verified content cleanup disabled.")
    row = db.get(model, row_id)
    if (row is None or row.is_deleted or row.content_expired_at is not None
            or row.fallback_created_at is None or not row.canonical_drive_file_id
            or not row.canonical_content_sha256 or row.backup_status != "backed_up"):
        return False
    parent_id = row.id if model is Document else row.document_id
    parent = db.get(Document, parent_id)
    if parent is None or parent.is_deleted or parent.owner_user_id != owner_id:
        return False
    fields = FIELDS[model]
    if has_mixed_plaintext(row, model.__tablename__, fields):
        db.rollback()
        return False
    snapshot = {"schema_version": 1, **_content_payload(model, row)}
    file_id, digest, age = row.canonical_drive_file_id, row.canonical_content_sha256, row.fallback_created_at
    # Remote helpers may commit; verify before acquiring the final database locks.
    payload = DriveContentStorage.download(db, owner_id, file_id, digest)
    # Legacy regular documents may have a content-only payload; a case snapshot
    # must never be cleared unless the external payload includes that exact value.
    if (model is Document and snapshot["template_values_snapshot"] is None
            and payload == {"schema_version": 1, "content": snapshot["content"]}):
        payload = {**payload, "template_values_snapshot": None}
    if payload != snapshot:
        db.rollback()
        return False
    parent = db.scalar(select(Document).where(Document.id == parent_id)
                       .with_for_update().execution_options(populate_existing=True))
    if parent is None or parent.is_deleted or parent.owner_user_id != owner_id:
        db.rollback()
        return False
    current = parent if model is Document else db.scalar(
        select(model).where(model.id == row_id).with_for_update()
        .execution_options(populate_existing=True))
    if (current is None or current.is_deleted or current.content_expired_at is not None
            or current.backup_status != "backed_up"
            or current.fallback_created_at != age or current.canonical_drive_file_id != file_id
            or current.canonical_content_sha256 != digest
            or (model is DocumentFormatVersion and current.document_id != parent_id)
            or has_mixed_plaintext(current, model.__tablename__, fields)
            or _content_payload(model, current) != {key: snapshot[key] for key in fields}):
        db.rollback()
        return False
    if dry_run:
        db.rollback()
        return True
    if model is Document:
        current.content = ""
        current.template_values_snapshot = None
    else:
        current.content_json = {}
        current.content_html = ""
    for field in fields:
        setattr(current, field + "_encrypted", None)
    current.fallback_created_at = None
    db.commit()
    return True


def run_verified_cleanup(db, *, dry_run=True, limit=25):
    if not dry_run and not settings.verified_content_cleanup_enabled:
        raise RuntimeError("Verified content cleanup disabled.")
    if not 1 <= limit <= 500:
        raise ValueError("Limit must be between 1 and 500")
    results = {"dry_run": dry_run, "verified": 0, "failed": 0}
    for model in FIELDS:
        query = select(model.id, Document.owner_user_id)
        if model is DocumentFormatVersion:
            query = query.join(Document, Document.id == model.document_id)
        rows = db.execute(query.where(
            Document.owner_user_id.in_(select(GoogleDriveConnection.user_id)),
            Document.is_deleted.is_(False),
            model.is_deleted.is_(False), model.content_expired_at.is_(None),
            model.fallback_created_at.is_not(None), model.canonical_drive_file_id.is_not(None),
            model.canonical_content_sha256.is_not(None), model.backup_status == "backed_up"
        ).order_by(*((model.fallback_created_at, model.id) if dry_run else
                     (func.random(),))).limit(limit)).all()
        for row_id, owner_id in rows:
            try:
                if clear_verified(db, model, row_id, owner_id, dry_run=dry_run):
                    results["verified"] += 1
                else:
                    db.rollback()
                    results["failed"] += 1
            except Exception as exc:
                db.rollback()
                results["failed"] += 1
                log.warning("Verified cleanup skipped: model=%s error=%s", model.__name__, type(exc).__name__)
    from app.services.verified_template_cleanup import run_template_cleanup
    results["templates"] = run_template_cleanup(db, dry_run=dry_run, limit=limit)
    return results
