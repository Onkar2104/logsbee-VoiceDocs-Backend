"""Retry pending human-readable DOCX backups without clearing canonical content."""
from datetime import datetime, timezone
import logging

from sqlalchemy import select, or_, func
from app.models.document import Document
from app.models.document_format_version import DocumentFormatVersion
from app.models.google_drive import GoogleDriveConnection
from app.models.user_settings import UserSettings
from app.services.drive_content_storage import DriveContentStorage
from app.services.google_drive_service import GoogleDriveService

log = logging.getLogger(__name__)


def retry_docx(db, model, row_id, owner_id):
    if model not in (Document, DocumentFormatVersion):
        raise ValueError("Unsupported DOCX resource")
    row = db.get(model, row_id)
    if (row is None or row.is_deleted or row.content_expired_at is not None
            or row.fallback_created_at is None or row.backup_status == "backed_up"
            or not row.canonical_drive_file_id or not row.canonical_content_sha256):
        return False
    parent_id = row.id if model is Document else row.document_id
    parent = db.get(Document, parent_id)
    if parent is None or parent.is_deleted or parent.owner_user_id != owner_id:
        return False
    fields = ("content", "template_values_snapshot") if model is Document else ("content_json", "content_html")
    from app.services.content_backup_worker import _backup_payload
    payload = {"schema_version": 1, **_backup_payload(model, row, fields)}
    snapshot = (row.fallback_created_at, row.canonical_drive_file_id,
                row.canonical_content_sha256, row.drive_file_id, parent.title,
                None if model is Document else row.version_number)
    remote = DriveContentStorage.download(db, owner_id, snapshot[1], snapshot[2])
    if remote != payload:
        db.rollback()
        return False
    # Folder creation may commit, so prepare it before acquiring write locks.
    connection = GoogleDriveService.connection(db, str(owner_id))
    if connection is None:
        db.rollback()
        return False
    if not snapshot[3] and not connection.documents_folder_id:
        token = GoogleDriveService._access_token(db, connection)
        GoogleDriveService._documents_folder(db, connection, token)
    parent = db.scalar(select(Document).where(Document.id == parent_id)
                       .with_for_update().execution_options(populate_existing=True))
    current = parent if model is Document else db.scalar(select(model).where(model.id == row_id)
                       .with_for_update().execution_options(populate_existing=True))
    if (parent is None or parent.is_deleted or parent.owner_user_id != owner_id
            or current is None or current.is_deleted or current.content_expired_at is not None
            or current.backup_status == "backed_up"
            or (model is DocumentFormatVersion and current.document_id != parent_id)
            or (current.fallback_created_at, current.canonical_drive_file_id,
                current.canonical_content_sha256, current.drive_file_id, parent.title,
                None if model is Document else current.version_number) != snapshot
            or _backup_payload(model, current, fields) != {field: payload[field] for field in fields}):
        db.rollback()
        return False
    html = payload["content"] if model is Document else payload["content_html"]
    title = parent.title if model is Document else f"{parent.title} - Formatted v{current.version_number}"
    if current.drive_file_id:
        saved = GoogleDriveService.update_drive_document(db, str(owner_id), current.drive_file_id, title, html)
    elif model is Document:
        saved = GoogleDriveService.upload_document(db, str(owner_id), str(row_id), title, html)
    else:
        saved = GoogleDriveService.upload_formatted_version(db, str(owner_id), str(parent_id),
                                                            current.version_number, parent.title, html)
    if not saved or not saved.get("id"):
        db.rollback()
        return False
    current.drive_file_id = saved["id"]
    current.drive_web_view_link = saved.get("webViewLink") or current.drive_web_view_link
    current.backup_status = "backed_up"
    current.last_backup_at = datetime.now(timezone.utc)
    db.commit()
    return True


def run_docx_recovery(db, *, owner_id=None, automatic=True, limit=25):
    if not 1 <= limit <= 500:
        raise ValueError("Limit must be between 1 and 500")
    owners = select(GoogleDriveConnection.user_id)
    if automatic:
        owners = owners.outerjoin(UserSettings, UserSettings.user_id == GoogleDriveConnection.user_id).where(
            or_(UserSettings.user_id.is_(None), UserSettings.automatic_backup_enabled.is_(True)))
    if owner_id is not None:
        owners = owners.where(GoogleDriveConnection.user_id == owner_id)
    result = {"total": 0, "backed_up": 0, "failed": 0}
    for model in (Document, DocumentFormatVersion):
        query = select(model.id, Document.owner_user_id)
        if model is DocumentFormatVersion:
            query = query.join(Document, Document.id == model.document_id)
        rows = db.execute(query.where(Document.owner_user_id.in_(owners),
            Document.is_deleted.is_(False), model.is_deleted.is_(False),
            model.content_expired_at.is_(None), model.fallback_created_at.is_not(None),
            model.backup_status != "backed_up", model.canonical_drive_file_id.is_not(None),
            model.canonical_content_sha256.is_not(None)
        ).order_by(*( (func.random(),) if automatic and owner_id is None else
                      (model.fallback_created_at, model.id) )).limit(limit)).all()
        for row_id, storage_owner in rows:
            result["total"] += 1
            try:
                ok = retry_docx(db, model, row_id, storage_owner)
                result["backed_up" if ok else "failed"] += 1
                if not ok:
                    db.rollback()
            except Exception as exc:
                db.rollback()
                result["failed"] += 1
                log.warning("DOCX recovery deferred: model=%s error=%s", model.__name__, type(exc).__name__)
    return result
