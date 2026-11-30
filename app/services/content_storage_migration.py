"""Inventory and stage existing content without deleting database copies.

Run with the application stopped and a current database backup.
Dry run performs database reads only; apply uploads and verifies remote content.
"""
import argparse
import json
from uuid import UUID

from sqlalchemy import select, func
from app.core.config import settings
from app.models.document import Document
from app.models.document_format_version import DocumentFormatVersion
from app.models.google_drive import AudioRecording, GoogleDriveConnection
from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.services.content_backup_worker import stage
from app.services.google_drive_service import GoogleDriveService
from app.services.audio_transcript_storage import backup_transcript
from app.services.system_template_storage_migration import link_system_templates
from app.services.template_content_storage import TemplateContentStorage
from app.services.legacy_snapshot_recovery import recover_legacy_snapshot


def candidates():
    d, v, t, tv, a = Document, DocumentFormatVersion, LegalTemplate, LegalTemplateVersion, AudioRecording
    return {
        "documents": select(d.id, d.owner_user_id).where(d.is_deleted.is_(False),
            d.content_expired_at.is_(None), d.fallback_created_at.is_not(None)),
        "legacy_case_snapshots": select(d.id, d.owner_user_id).where(d.is_deleted.is_(False),
            d.content_expired_at.is_(None), d.fallback_created_at.is_(None),
            d.template_values_snapshot.is_not(None), d.content == "",
            d.canonical_drive_file_id.is_not(None), d.canonical_content_sha256.is_not(None)),
        "formatted_versions": select(v.id, d.owner_user_id).join(d, d.id == v.document_id).where(
            d.is_deleted.is_(False), v.is_deleted.is_(False), v.content_expired_at.is_(None),
            v.fallback_created_at.is_not(None)),
        "custom_templates": select(tv.id, func.coalesce(tv.storage_owner_user_id, t.created_by).label("owner_id"))
            .join(t, t.id == tv.template_id).where(t.template_scope == "custom",
            tv.content_expired_at.is_(None), tv.fallback_created_at.is_not(None)),
        "audio": select(a.id, a.user_id).where(a.is_deleted.is_(False),
            a.content_expired_at.is_(None), a.file_data.is_not(None)),
        "transcripts": select(a.id, a.user_id).where(a.is_deleted.is_(False),
            a.transcript_expired_at.is_(None), a.transcript.is_not(None)),
    }


def migrate(db, *, apply=False, owner_id=None, batch_size=25):
    if not 1 <= batch_size <= 100:
        raise ValueError("Batch size must be between 1 and 100.")
    if apply and (settings.cron_enabled or settings.verified_content_cleanup_enabled
                  or settings.content_expiration_apply_enabled):
        raise RuntimeError("Disable CRON, verified cleanup and expiration apply before migration.")
    connected = set(db.scalars(select(GoogleDriveConnection.user_id)).all())
    report = {"mode": "apply" if apply else "dry-run", "database_copies_preserved": True,
              "categories": {}, "limitations": [
                  "Conflicting legacy snapshots require manual review; neither copy is deleted.",
                  "Unmatched system template versions require separate repository export.",
                  "Deleted, expired and fully migrated resources are excluded.",
                  "Legacy DOCX backup status is not changed by canonical staging."
              ]}
    if owner_id is None:
        report["system_templates"] = link_system_templates(db, apply=apply)
        if apply:
            db.commit()
        else:
            db.rollback()
    for kind, query in candidates().items():
        base = query.subquery()
        rid, owner = list(base.c)
        counts = {"eligible": 0, "disconnected": 0, "verified": 0, "failed": 0,
                  "errors_by_type": {}}
        report["categories"][kind] = counts
        last_id = None
        while True:
            page = select(rid, owner)
            if owner_id is not None:
                page = page.where(owner == owner_id)
            if last_id is not None:
                page = page.where(rid > last_id)
            rows = db.execute(page.order_by(rid).limit(batch_size)).all()
            if not rows:
                break
            last_id = rows[-1][0]
            for resource_id, storage_owner in rows:
                if storage_owner not in connected:
                    counts["disconnected"] += 1
                    continue
                counts["eligible"] += 1
                if not apply:
                    continue
                try:
                    if kind == "legacy_case_snapshots":
                        ok = recover_legacy_snapshot(db, resource_id, storage_owner)
                    elif kind == "audio":
                        outcome = GoogleDriveService.backup_recording(db, str(storage_owner),
                            resource_id, preserve_fallback=True)
                        ok = outcome["backup_status"] == "backed_up"
                    elif kind == "transcripts":
                        ok = backup_transcript(db, storage_owner, resource_id, clear=False) == "backed_up"
                    else:
                        model, fields = {
                            "documents": (Document, ("content", "template_values_snapshot")),
                            "formatted_versions": (DocumentFormatVersion, ("content_json", "content_html")),
                            "custom_templates": (LegalTemplateVersion, TemplateContentStorage.FIELDS),
                        }[kind]
                        ok = stage(db, model, resource_id, storage_owner, fields, verify_readback=True)
                    if not ok:
                        raise RuntimeError("Verification failed or content changed.")
                    counts["verified"] += 1
                except Exception as exc:
                    db.rollback()
                    counts["failed"] += 1
                    name = type(exc).__name__
                    counts["errors_by_type"][name] = counts["errors_by_type"].get(name, 0) + 1
    db.rollback()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--owner-id", type=UUID)
    parser.add_argument("--batch-size", type=int, default=25)
    args = parser.parse_args()
    if args.apply and settings.environment.lower() in ("prod", "production"):
        parser.error("Apply is restricted to non-production environments during development.")
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        result = migrate(db, apply=args.apply, owner_id=args.owner_id, batch_size=args.batch_size)
    print(json.dumps(result, indent=2))
    return 2 if any(x["failed"] for x in result["categories"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
