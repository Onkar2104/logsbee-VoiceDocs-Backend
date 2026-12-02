"""Inventory and encrypt retained fallback fields; never delete rows or Drive files.

Apply is intentionally restricted to local PostgreSQL until integration tests
and production rollout procedures have been reviewed.
"""
import argparse
import json

from sqlalchemy import select, or_, and_, text, Text
from app.core.config import settings
from app.core.fallback_encryption_config import configured_read_cipher
from app.models.document import Document
from app.models.document_format_version import DocumentFormatVersion
from app.models.google_drive import AudioRecording
from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.services.fallback_payload_codec import read_field
from app.services.fallback_row_storage import write_payload

REVISION = "0043_workspace_security_alerts"


def categories():
    d, v, a, t = Document, DocumentFormatVersion, AudioRecording, LegalTemplateVersion
    return {
        "documents": (d, ("content", "template_values_snapshot"),
            d.content_expired_at.is_(None) & d.fallback_created_at.is_not(None)),
        "legacy_case_snapshots": (d, ("template_values_snapshot",),
            d.template_values_snapshot.is_not(None)),
        "versions": (v, ("content_json", "content_html"),
            v.content_expired_at.is_(None) & v.fallback_created_at.is_not(None)),
        "version_metadata": (v, ("legal_metadata",), v.legal_metadata.is_not(None)),
        "audio": (a, ("file_data",), a.content_expired_at.is_(None)),
        "transcripts": (a, ("transcript",), a.transcript_expired_at.is_(None)),
        "custom_templates": (t, ("content_html", "original_content_html", "formatted_content_html"),
            t.content_expired_at.is_(None) & t.fallback_created_at.is_not(None) &
            t.template_id.in_(select(LegalTemplate.id).where(LegalTemplate.template_scope == "custom"))),
    }


def pending_values(row, fields):
    return {field: getattr(row, field) for field in fields
            if getattr(row, field + "_encrypted") is None
            and getattr(row, field) is not None}


def migrate(db, *, apply=False, category=None, batch_size=25):
    if not 1 <= batch_size <= 100:
        raise ValueError("Batch size must be between 1 and 100")
    if apply:
        if not settings.fallback_content_encryption_enabled:
            raise RuntimeError("Encryption must be enabled for migration")
        configured_read_cipher(settings)
    report = {"dry_run": not apply, "categories": {}}
    for name, (model, fields, eligible) in categories().items():
        if category is not None and name != category:
            continue
        counts = {"candidates": 0, "encrypted": 0, "failed": 0, "mixed_fields": 0}
        report["categories"][name] = counts
        predicate = or_(*(and_(getattr(model, field + "_encrypted").is_(None),
                               getattr(model, field).is_not(None)) for field in fields))
        # Report non-placeholder plaintext alongside ciphertext; never discard a
        # potentially divergent copy automatically.
        from sqlalchemy import func
        for field in fields:
            column = getattr(model, field)
            mixed = and_(getattr(model, field + "_encrypted").is_not(None), column.is_not(None))
            if field in ("content", "content_html", "original_content_html", "formatted_content_html"):
                mixed = and_(mixed, column != "")
            elif field in ("content_json", "legal_metadata"):
                mixed = and_(mixed, column.cast(Text) != "{}") if field == "content_json" else mixed
            counts["mixed_fields"] += db.scalar(select(func.count()).select_from(model).where(eligible, mixed))
        db.rollback()
        cursor = None
        while True:
            query = select(model.id).where(eligible, predicate)
            if cursor is not None:
                query = query.where(model.id > cursor)
            ids = db.scalars(query.order_by(model.id).limit(batch_size)).all()
            db.rollback()
            if not ids:
                break
            cursor = ids[-1]
            for row_id in ids:
                try:
                    query = select(model).where(model.id == row_id, eligible, predicate)
                    if apply:
                        query = query.with_for_update().execution_options(populate_existing=True)
                    row = db.scalar(query)
                    if row is None:
                        db.rollback()
                        continue
                    values = pending_values(row, fields)
                    if not values:
                        db.rollback()
                        continue
                    counts["candidates"] += 1
                    if not apply:
                        db.rollback()
                        continue
                    write_payload(settings, row, model.__tablename__, values)
                    db.flush()
                    for field, expected in values.items():
                        envelope = getattr(row, field + "_encrypted")
                        if envelope is None or read_field(settings, model.__tablename__, row_id,
                                field, plaintext=None, envelope=envelope) != expected:
                            raise RuntimeError("Encryption verification failed")
                    db.commit()
                    counts["encrypted"] += 1
                except Exception:
                    db.rollback()
                    counts["failed"] += 1
    return report


def verify_target(db, *, apply, database, backup_confirmed):
    url = db.get_bind().url
    if (url.get_backend_name() != "postgresql" or url.database != database
            or any(key in url.query for key in ("host", "hostaddr", "dbname", "service", "options"))):
        raise RuntimeError("Database target does not match confirmation")
    if apply:
        if (settings.environment.strip().lower() in ("prod", "production")
                or url.host not in ("localhost", "127.0.0.1", "::1")
                or not backup_confirmed):
            raise RuntimeError("Apply requires a confirmed local PostgreSQL backup; production apply is blocked")
        if any((settings.cron_enabled, settings.verified_content_cleanup_enabled,
                settings.content_expiration_apply_enabled, settings.trash_cleanup_apply_enabled)):
            raise RuntimeError("Disable CRON and destructive cleanup flags before migration")
    actual, schema = db.execute(text("SELECT current_database(), current_schema()")).one()
    if actual != database or schema != "public":
        raise RuntimeError("Unexpected database or schema")
    revisions = db.execute(text("SELECT version_num FROM public.alembic_version")).scalars().all()
    db.rollback()
    if revisions != [REVISION]:
        raise RuntimeError("Expected fallback encryption Alembic revision")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-database", required=True)
    parser.add_argument("--backup-confirmed", action="store_true")
    parser.add_argument("--category", choices=tuple(categories()))
    parser.add_argument("--batch-size", type=int, default=25)
    args = parser.parse_args()
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        verify_target(db, apply=args.apply, database=args.confirm_database,
                      backup_confirmed=args.backup_confirmed)
        report = migrate(db, apply=args.apply, category=args.category, batch_size=args.batch_size)
    print(json.dumps(report, indent=2))
    return 2 if any(item["failed"] or item["mixed_fields"] for item in report["categories"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
