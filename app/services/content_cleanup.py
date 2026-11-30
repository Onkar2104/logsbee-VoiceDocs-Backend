"""Verify and remove redundant local fallback content, never remote files or rows.

Stop the application and take a tested database backup before applying.
The CLI is deliberately restricted to explicitly confirmed loopback PostgreSQL.
"""
import argparse
import json
import sys
from time import monotonic

from sqlalchemy import select, text
from app.core.config import settings
from app.models.document import Document
from app.models.document_format_version import DocumentFormatVersion
from app.models.google_drive import AudioRecording, GoogleDriveConnection
from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.services.drive_content_storage import DriveContentStorage
from app.services.google_drive_service import GoogleDriveService, DRIVE_API
from app.services.verified_content_cleanup import clear_verified
from app.services.verified_template_cleanup import clear_verified_template

CATEGORIES = ("documents", "formatted_versions", "system_templates",
              "custom_templates", "audio", "transcripts")


def ensure_apply_allowed(db, *, confirmed_database, backup_confirmed):
    if settings.environment.strip().lower() not in ("local", "dev", "development", "test", "testing"):
        raise RuntimeError("Apply requires a local or development environment.")
    if settings.cron_enabled or settings.content_expiration_apply_enabled:
        raise RuntimeError("Disable CRON and expiration apply first.")
    if not settings.verified_content_cleanup_enabled:
        raise RuntimeError("Enable verified cleanup for this command only.")
    if not backup_confirmed or not confirmed_database:
        raise RuntimeError("Explicit database name and backup confirmation required.")
    url = db.get_bind().url
    if (url.get_backend_name() != "postgresql" or url.host not in ("localhost", "127.0.0.1", "::1")
            or url.query or url.database != confirmed_database):
        raise RuntimeError("Apply requires the confirmed loopback PostgreSQL database without URL overrides.")
    actual = db.scalar(text("SELECT current_database()"))
    db.rollback()
    if actual != confirmed_database:
        raise RuntimeError("Connected database does not match confirmation.")


def candidates():
    d, v, t, tv, a = Document, DocumentFormatVersion, LegalTemplate, LegalTemplateVersion, AudioRecording
    return {
        "documents": select(d.id, d.owner_user_id).where(d.is_deleted.is_(False),
            d.content_expired_at.is_(None), d.fallback_created_at.is_not(None)),
        "formatted_versions": select(v.id, d.owner_user_id).join(d, d.id == v.document_id).where(
            d.is_deleted.is_(False), v.is_deleted.is_(False), v.content_expired_at.is_(None),
            v.fallback_created_at.is_not(None)),
        "system_templates": select(tv.id, t.created_by).join(t, t.id == tv.template_id).where(
            t.template_scope == "system", tv.content_expired_at.is_(None), tv.fallback_created_at.is_not(None)),
        "custom_templates": select(tv.id, tv.storage_owner_user_id).join(t, t.id == tv.template_id).where(
            t.template_scope == "custom", tv.content_expired_at.is_(None), tv.fallback_created_at.is_not(None)),
        "audio": select(a.id, a.user_id).where(a.is_deleted.is_(False),
            a.content_expired_at.is_(None), a.file_data.is_not(None)),
        "transcripts": select(a.id, a.user_id).where(a.is_deleted.is_(False),
            a.transcript_expired_at.is_(None), a.transcript.is_not(None)),
    }


def clear_recording_copy(db, row_id, owner_id, *, transcript=False, dry_run=True):
    if not dry_run and not settings.verified_content_cleanup_enabled:
        raise RuntimeError("Verified content cleanup disabled.")
    row = db.get(AudioRecording, row_id)
    def snapshot(item):
        if item is None or item.is_deleted or item.user_id != owner_id:
            return None
        if transcript:
            if (item.transcript_expired_at is not None or item.transcript is None
                    or not item.transcript_drive_file_id or not item.transcript_sha256):
                return None
            return (item.transcript, item.transcript_drive_file_id, item.transcript_sha256,
                    item.transcript_fallback_created_at)
        if (item.content_expired_at is not None or item.file_data is None
                or not item.drive_file_id or item.backup_status != "backed_up"):
            return None
        return (item.file_data, item.drive_file_id, item.backup_status, item.fallback_created_at)
    before = snapshot(row)
    if before is None:
        return False
    if transcript:
        remote = DriveContentStorage.download(db, owner_id, before[1], before[2])
        matches = remote == {"schema_version": 1, "transcript": before[0]}
    else:
        connection = GoogleDriveService.connection(db, str(owner_id))
        if connection is None:
            return False
        token = GoogleDriveService._access_token(db, connection)
        remote = GoogleDriveService._drive_request(
            "GET", f"{DRIVE_API}/files/{before[1]}", token, params={"alt": "media"}).content
        matches = remote == before[0]
    if not matches:
        db.rollback()
        return False
    current = db.scalar(select(AudioRecording).where(AudioRecording.id == row_id)
                        .with_for_update().execution_options(populate_existing=True))
    if snapshot(current) != before:
        db.rollback()
        return False
    if dry_run:
        db.rollback()
        return True
    if transcript:
        current.transcript = None
        current.transcript_fallback_created_at = None
    else:
        current.file_data = None
        current.fallback_created_at = None
    db.commit()
    return True


def retention_reason(db, kind, rid, owner, connected):
    if kind != "system_templates" and owner not in connected:
        return "drive_disconnected_or_owner_missing"
    if kind in ("documents", "formatted_versions"):
        model = Document if kind == "documents" else DocumentFormatVersion
        row = db.get(model, rid)
        if row is None:
            return "resource_missing"
        if not row.canonical_drive_file_id or not row.canonical_content_sha256:
            return "canonical_backup_missing"
        if row.backup_status != "backed_up":
            return "docx_backup_pending"
    elif kind in ("system_templates", "custom_templates"):
        row = db.get(LegalTemplateVersion, rid)
        if row is None or not row.canonical_content_sha256:
            return "canonical_backup_missing"
        if kind == "system_templates":
            path = row.repository_content_path or ""
            if not (path.startswith("catalog-v1:") or path.endswith(".json")):
                return "versioned_repository_reference_required"
        elif not row.canonical_drive_file_id:
            return "canonical_backup_missing"
    else:
        row = db.get(AudioRecording, rid)
        if row is None:
            return "resource_missing"
        if kind == "transcripts":
            if not row.transcript_drive_file_id or not row.transcript_sha256:
                return "transcript_backup_missing"
        elif not row.drive_file_id or row.backup_status != "backed_up":
            return "audio_backup_pending"
    return None


def run_cleanup(db, *, apply=False, category=None, confirmed_database=None,
                backup_confirmed=False, batch_size=50, progress=None):
    if not 1 <= batch_size <= 100:
        raise ValueError("Batch size must be between 1 and 100.")
    if category is not None and category not in CATEGORIES:
        raise ValueError("Unknown cleanup category.")
    if apply:
        ensure_apply_allowed(db, confirmed_database=confirmed_database,
                             backup_confirmed=backup_confirmed)
    connected = set(db.scalars(select(GoogleDriveConnection.user_id)).all())
    result = {"mode": "apply" if apply else "dry-run", "categories": {},
              "deletes_records_or_drive_files": False}
    start = monotonic()
    for kind, query in candidates().items():
        if category is not None and kind != category:
            continue
        counts = {"examined": 0, "verified": 0, "cleared": 0, "retained": 0,
                  "failed": 0, "retained_by_reason": {}, "errors_by_type": {}}
        result["categories"][kind] = counts
        if progress:
            progress(f"{kind}: starting")
        last = None
        base = query.subquery()
        rid, owner = list(base.c)
        while True:
            page = select(rid, owner)
            if last is not None:
                page = page.where(rid > last)
            rows = db.execute(page.order_by(rid).limit(batch_size)).all()
            if not rows:
                break
            last = rows[-1][0]
            for resource_id, owner_id in rows:
                counts["examined"] += 1
                try:
                    reason = retention_reason(db, kind, resource_id, owner_id, connected)
                    if reason:
                        counts["retained"] += 1
                        reasons = counts["retained_by_reason"]
                        reasons[reason] = reasons.get(reason, 0) + 1
                        db.rollback()
                        continue
                    if kind in ("documents", "formatted_versions"):
                        model = Document if kind == "documents" else DocumentFormatVersion
                        ok = clear_verified(db, model, resource_id, owner_id, dry_run=not apply)
                    elif kind in ("system_templates", "custom_templates"):
                        ok = clear_verified_template(db, resource_id, dry_run=not apply)
                    else:
                        ok = clear_recording_copy(db, resource_id, owner_id,
                                                  transcript=kind == "transcripts", dry_run=not apply)
                    if not ok:
                        raise RuntimeError("Verification failed or resource changed.")
                    counts["verified"] += 1
                    if apply:
                        counts["cleared"] += 1
                except Exception as exc:
                    db.rollback()
                    counts["failed"] += 1
                    name = type(exc).__name__
                    counts["errors_by_type"][name] = counts["errors_by_type"].get(name, 0) + 1
                finally:
                    if progress and (counts["examined"] % 10 == 0 or counts["failed"]):
                        progress(f"  {kind}: {counts['examined']} examined, {counts['verified']} verified, "
                                 f"{counts['cleared']} cleared, {counts['retained']} retained, "
                                 f"{counts['failed']} failed | {monotonic() - start:.0f}s")
        if progress:
            progress(f"{kind}: finished ({counts['examined']} examined)")
    db.rollback()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--category", choices=CATEGORIES)
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--confirm-database")
    parser.add_argument("--backup-confirmed", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        result = run_cleanup(db, apply=args.apply, category=args.category,
                             confirmed_database=args.confirm_database, backup_confirmed=args.backup_confirmed,
                             batch_size=args.batch_size, progress=None if args.quiet else
                             lambda message: print(message, file=sys.stderr, flush=True))
    print(json.dumps(result, indent=2))
    return 2 if any(c["failed"] for c in result["categories"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
