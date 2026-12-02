"""Retention inventory and bounded expiration of unbacked content."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func, or_
from app.core.config import settings
from app.models.document import Document
from app.models.document_format_version import DocumentFormatVersion
from app.models.google_drive import AudioRecording
from app.models.legal_template import LegalTemplate, LegalTemplateVersion


def retention_inventory(db, *, now=None):
    now = now or datetime.now(timezone.utc)
    days = settings.content_retention_days
    if days != 15:
        raise ValueError("Content retention must be 15 days.")
    categories = {
        "documents": select(Document).where(Document.is_deleted.is_(False),
            Document.canonical_content_sha256.is_(None), Document.canonical_drive_file_id.is_(None), Document.drive_file_id.is_(None), Document.backup_status != "backed_up", Document.content_expired_at.is_(None)),
        "versions": select(DocumentFormatVersion).join(Document,
            Document.id == DocumentFormatVersion.document_id).where(
            Document.is_deleted.is_(False), DocumentFormatVersion.is_deleted.is_(False),
            DocumentFormatVersion.canonical_content_sha256.is_(None), DocumentFormatVersion.canonical_drive_file_id.is_(None), DocumentFormatVersion.drive_file_id.is_(None),
            DocumentFormatVersion.backup_status != "backed_up", DocumentFormatVersion.content_expired_at.is_(None)),
        "custom_templates": select(LegalTemplateVersion).join(LegalTemplate).where(
            LegalTemplate.template_scope == "custom", LegalTemplateVersion.canonical_content_sha256.is_(None), LegalTemplateVersion.canonical_drive_file_id.is_(None),
            LegalTemplateVersion.content_expired_at.is_(None)),
        "audio": select(AudioRecording).where(AudioRecording.is_deleted.is_(False),
            or_(AudioRecording.file_data.is_not(None), AudioRecording.file_data_encrypted.is_not(None)), AudioRecording.content_expired_at.is_(None),
            AudioRecording.drive_file_id.is_(None), AudioRecording.backup_status != "backed_up"),
        "transcripts": select(AudioRecording).where(AudioRecording.is_deleted.is_(False),
            or_(AudioRecording.transcript.is_not(None), AudioRecording.transcript_encrypted.is_not(None)), AudioRecording.transcript_expired_at.is_(None),
            AudioRecording.transcript_drive_file_id.is_(None), AudioRecording.transcript_sha256.is_(None)),
    }
    result = {}
    for name, query in categories.items():
        pending = query.subquery()
        age = pending.c.transcript_fallback_created_at if name == "transcripts" else pending.c.fallback_created_at
        result[name] = {}
        for label, minimum, maximum in (("day_7_to_11", 7, 12), ("day_12_to_13", 12, 14),
                                       ("day_14", 14, 15), ("expired", 15, None)):
            count = select(func.count()).select_from(pending).where(age <= now - timedelta(days=minimum))
            if maximum is not None:
                count = count.where(age > now - timedelta(days=maximum))
            result[name][label] = db.scalar(count)
    return {"dry_run": True, "retention_days": days, "categories": result}


def expire_unbacked_content(db, *, dry_run=True, now=None, limit=100):
    """Expire only explicitly unbacked resources. Never delete Drive files or rows."""
    if settings.content_retention_days != 15:
        raise ValueError("Content retention must be 15 days.")
    if not dry_run and not (settings.cron_enabled and settings.cron_content_expiration_enabled
                            and settings.content_expiration_apply_enabled):
        raise RuntimeError("Destructive content expiration is disabled.")
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=15)
    queries = (
        ("documents", Document, select(Document).where(
            Document.canonical_content_sha256.is_(None), Document.canonical_drive_file_id.is_(None), Document.drive_file_id.is_(None),
            Document.backup_status != "backed_up", Document.is_deleted.is_(False))),
        ("versions", DocumentFormatVersion, select(DocumentFormatVersion).where(
            DocumentFormatVersion.canonical_content_sha256.is_(None), DocumentFormatVersion.canonical_drive_file_id.is_(None), DocumentFormatVersion.drive_file_id.is_(None),
            DocumentFormatVersion.backup_status != "backed_up",
            DocumentFormatVersion.is_deleted.is_(False),
            DocumentFormatVersion.document_id.in_(select(Document.id).where(Document.is_deleted.is_(False))))),
        ("custom_templates", LegalTemplateVersion, select(LegalTemplateVersion).where(
            LegalTemplateVersion.template_id.in_(select(LegalTemplate.id).where(
                LegalTemplate.template_scope == "custom")),
            LegalTemplateVersion.canonical_content_sha256.is_(None),
            LegalTemplateVersion.canonical_drive_file_id.is_(None))),
        ("audio", AudioRecording, select(AudioRecording).where(
            or_(AudioRecording.file_data.is_not(None), AudioRecording.file_data_encrypted.is_not(None)), AudioRecording.drive_file_id.is_(None),
            AudioRecording.backup_status != "backed_up", AudioRecording.is_deleted.is_(False))),
    )
    result = {}
    for name, model, query in queries:
        query = query.where(model.content_expired_at.is_(None),
                            model.fallback_created_at <= cutoff).order_by(
                            model.fallback_created_at, model.id).limit(limit)
        if not dry_run:
            query = query.with_for_update(skip_locked=True).execution_options(populate_existing=True)
        rows = db.scalars(query).all()
        result[name] = len(rows)
        if dry_run:
            continue
        for row in rows:
            if model is Document:
                row.content = ""
                row.template_values_snapshot = None
                row.content_encrypted = None
                row.template_values_snapshot_encrypted = None
            elif model is DocumentFormatVersion:
                row.content_html = ""
                row.content_json = {}
                row.content_html_encrypted = None
                row.content_json_encrypted = None
                row.legal_metadata = None
                row.legal_metadata_encrypted = None
            elif model is LegalTemplateVersion:
                # Preserve null/non-null shape required by existing activation constraints.
                row.content_html = ""
                if row.original_content_html is not None:
                    row.original_content_html = ""
                if row.formatted_content_html is not None:
                    row.formatted_content_html = ""
                row.content_html_encrypted = None
                row.original_content_html_encrypted = None
                row.formatted_content_html_encrypted = None
            else:
                row.file_data = None
                row.file_data_encrypted = None
            row.content_expired_at = now
        db.commit()
    query = select(AudioRecording).where(
        AudioRecording.is_deleted.is_(False), AudioRecording.transcript_expired_at.is_(None),
        or_(AudioRecording.transcript.is_not(None), AudioRecording.transcript_encrypted.is_not(None)), AudioRecording.transcript_drive_file_id.is_(None),
        AudioRecording.transcript_sha256.is_(None),
        AudioRecording.transcript_fallback_created_at <= cutoff
    ).order_by(AudioRecording.transcript_fallback_created_at, AudioRecording.id).limit(limit)
    if not dry_run:
        query = query.with_for_update(skip_locked=True).execution_options(populate_existing=True)
    transcripts = db.scalars(query).all()
    result["transcripts"] = len(transcripts)
    if not dry_run:
        for row in transcripts:
            row.transcript = None
            row.transcript_encrypted = None
            row.transcript_expired_at = now
        db.commit()
    return {"dry_run": dry_run, "retention_days": 15, "candidates" if dry_run else "expired": result}


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", required=True)
    parser.parse_args()
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        print(json.dumps({"inventory": retention_inventory(db), "expiration": expire_unbacked_content(db)}))
