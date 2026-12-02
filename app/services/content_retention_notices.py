"""Create persistent warnings for pending content, without reading its payload."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select, func, or_
from sqlalchemy.dialects.postgresql import insert
from app.models.document import Document
from app.models.document_format_version import DocumentFormatVersion
from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.models.google_drive import AudioRecording, ContentRetentionNotice


def pending_resources():
    d, v, t, tv, a = Document, DocumentFormatVersion, LegalTemplate, LegalTemplateVersion, AudioRecording
    return {
        "document": select(d.id.label("resource_id"), d.owner_user_id.label("owner_id"), d.fallback_created_at.label("started")).where(
            d.is_deleted.is_(False), d.content_expired_at.is_(None), d.canonical_content_sha256.is_(None), d.canonical_drive_file_id.is_(None), d.drive_file_id.is_(None), d.backup_status != "backed_up"),
        "formatted_version": select(v.id.label("resource_id"), d.owner_user_id.label("owner_id"), v.fallback_created_at.label("started")).join(
            d, d.id == v.document_id).where(d.is_deleted.is_(False), v.is_deleted.is_(False),
            v.content_expired_at.is_(None), v.canonical_content_sha256.is_(None), v.canonical_drive_file_id.is_(None), v.drive_file_id.is_(None), v.backup_status != "backed_up"),
        "custom_template": select(tv.id.label("resource_id"), func.coalesce(tv.storage_owner_user_id, t.created_by).label("owner_id"),
            tv.fallback_created_at.label("started")).join(t, t.id == tv.template_id).where(
            t.template_scope == "custom", tv.content_expired_at.is_(None), tv.canonical_content_sha256.is_(None), tv.canonical_drive_file_id.is_(None)),
        "audio": select(a.id.label("resource_id"), a.user_id.label("owner_id"), a.fallback_created_at.label("started")).where(
            a.is_deleted.is_(False), a.content_expired_at.is_(None), or_(a.file_data.is_not(None), a.file_data_encrypted.is_not(None)), a.drive_file_id.is_(None), a.backup_status != "backed_up"),
        "transcript": select(a.id.label("resource_id"), a.user_id.label("owner_id"), a.transcript_fallback_created_at.label("started")).where(
            a.is_deleted.is_(False), a.transcript_expired_at.is_(None), or_(a.transcript.is_not(None), a.transcript_encrypted.is_not(None)),
            a.transcript_drive_file_id.is_(None), a.transcript_sha256.is_(None)),
    }


def generate_retention_notices(db, *, owner_id=None, now=None, limit=500):
    now = now or datetime.now(timezone.utc)
    created = 0
    n = ContentRetentionNotice
    for kind, query in pending_resources().items():
        p = query.subquery()
        for threshold, end in ((7, 12), (12, 14), (14, 15)):
            existing = select(n.id).where(
                n.user_id == p.c.owner_id, n.resource_type == kind,
                n.resource_id == p.c.resource_id, n.fallback_started_at == p.c.started,
                n.threshold == threshold).correlate(p).exists()
            candidates = select(p).where(p.c.owner_id.is_not(None),
                p.c.started <= now - timedelta(days=threshold),
                p.c.started > now - timedelta(days=end), ~existing)
            if owner_id is not None:
                candidates = candidates.where(p.c.owner_id == owner_id)
            for resource_id, owner, started in db.execute(candidates.order_by(p.c.started, p.c.resource_id).limit(limit)):
                result = db.execute(insert(n).values(id=uuid4(), user_id=owner,
                    resource_type=kind, resource_id=resource_id, fallback_started_at=started,
                    threshold=threshold, created_at=now).on_conflict_do_nothing(
                    constraint="uq_retention_notice_event").returning(n.id))
                # ORM execution with psycopg may report rowcount=-1. RETURNING
                # emits one ID on insertion and none on a uniqueness conflict.
                if result.scalar_one_or_none() is not None:
                    created += 1
    db.commit()
    return {"created": created}


def active_notices(db, owner_id):
    """Suppress stale warnings once the corresponding fallback is backed up or expires."""
    n = ContentRetentionNotice
    from sqlalchemy import or_, and_
    conditions = []
    for kind, query in pending_resources().items():
        p = query.subquery()
        conditions.append(and_(n.resource_type == kind, select(p.c.resource_id).where(
            p.c.owner_id == n.user_id, p.c.resource_id == n.resource_id,
            p.c.started == n.fallback_started_at).correlate(n).exists()))
    return select(n).where(n.user_id == owner_id, or_(*conditions))
