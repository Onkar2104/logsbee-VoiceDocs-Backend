"""Inventory and stage existing content without deleting database copies.

Run with the application stopped and a current database backup.
Dry run performs database reads only; apply uploads and verifies remote content.
"""
import argparse
import json
import os
import sys
from time import monotonic
from uuid import UUID

import httpx
from fastapi import HTTPException

from sqlalchemy import select, func, or_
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
            or_(d.template_values_snapshot.is_not(None), d.template_values_snapshot_encrypted.is_not(None)),
            d.content == "", d.content_encrypted.is_(None),
            d.canonical_drive_file_id.is_not(None), d.canonical_content_sha256.is_not(None)),
        "formatted_versions": select(v.id, d.owner_user_id).join(d, d.id == v.document_id).where(
            d.is_deleted.is_(False), v.is_deleted.is_(False), v.content_expired_at.is_(None),
            v.fallback_created_at.is_not(None)),
        "custom_templates": select(tv.id, func.coalesce(tv.storage_owner_user_id, t.created_by).label("owner_id"))
            .join(t, t.id == tv.template_id).where(t.template_scope == "custom",
            tv.content_expired_at.is_(None), tv.fallback_created_at.is_not(None)),
        "audio": select(a.id, a.user_id).where(a.is_deleted.is_(False),
            a.content_expired_at.is_(None), or_(a.file_data.is_not(None), a.file_data_encrypted.is_not(None))),
        "transcripts": select(a.id, a.user_id).where(a.is_deleted.is_(False),
            a.transcript_expired_at.is_(None), or_(a.transcript.is_not(None), a.transcript_encrypted.is_not(None))),
    }


def failure_reason(exc):
    """Return safe diagnostic codes, never provider bodies, URLs or credentials."""
    if not isinstance(exc, HTTPException):
        return type(exc).__name__
    status = exc.status_code
    cause = exc.__cause__
    if isinstance(cause, httpx.HTTPStatusError):
        response = cause.response
        reason = None
        try:
            error = response.json().get("error")
            if isinstance(error, dict):
                entries = error.get("errors") or []
                reason = entries[0].get("reason") if entries and isinstance(entries[0], dict) else error.get("status")
            elif isinstance(error, str):
                reason = error
        except (ValueError, AttributeError, TypeError):
            pass
        known = {
            "invalid_grant", "invalid_client", "invalid_scope", "invalid_request",
            "notFound", "fileNotFound", "forbidden", "insufficientFilePermissions",
            "insufficientPermissions", "storageQuotaExceeded", "rateLimitExceeded",
            "userRateLimitExceeded", "dailyLimitExceeded", "quotaExceeded",
            "backendError", "authError", "invalidCredentials", "badRequest",
            "NOT_FOUND", "PERMISSION_DENIED", "RESOURCE_EXHAUSTED", "UNAUTHENTICATED",
            "INVALID_ARGUMENT", "INTERNAL", "UNAVAILABLE",
        }
        return f"google_http_{response.status_code}" + (f":{reason}" if isinstance(reason, str) and reason in known else "")
    if isinstance(cause, httpx.TimeoutException):
        return "google_network_timeout"
    if isinstance(cause, httpx.RequestError):
        return "google_network_error"
    detail = exc.detail if isinstance(exc.detail, str) else ""
    if status == 401:
        return "google_connection_expired_or_revoked"
    if "credentials cannot be decrypted" in detail:
        return "google_credentials_decryption_failed"
    if "integrity check failed" in detail:
        return "content_sha256_mismatch"
    if "upload could not be verified" in detail:
        return "upload_size_or_checksum_mismatch"
    if "verification failed" in detail.lower():
        return "remote_readback_mismatch"
    if "Connect Google Drive" in detail or "Reconnect" in detail:
        return "drive_connection_required"
    return f"http_{status}"


def migrate(db, *, apply=False, owner_id=None, batch_size=25, progress=None, category=None):
    if not 1 <= batch_size <= 100:
        raise ValueError("Batch size must be between 1 and 100.")
    if apply and (settings.cron_enabled or settings.verified_content_cleanup_enabled
                  or settings.content_expiration_apply_enabled):
        raise RuntimeError("Disable CRON, verified cleanup and expiration apply before migration.")
    queries = candidates()
    if category is not None and category not in queries:
        raise ValueError("Unknown migration category.")
    connected = set(db.scalars(select(GoogleDriveConnection.user_id)).all())
    owner_aliases = {}
    started = monotonic()
    report = {"mode": "apply" if apply else "dry-run", "database_copies_preserved": True,
              "categories": {}, "limitations": [
                  "Conflicting legacy snapshots require manual review; neither copy is deleted.",
                  "Unmatched system template versions require separate repository export.",
                  "Deleted, expired and fully migrated resources are excluded.",
                  "Legacy DOCX backup status is not changed by canonical staging."
              ]}
    if owner_id is None and category is None:
        if progress:
            progress("Checking system templates...")
        report["system_templates"] = link_system_templates(db, apply=apply)
        if apply:
            db.commit()
        else:
            db.rollback()
    for kind, query in queries.items():
        if category is not None and kind != category:
            continue
        base = query.subquery()
        rid, owner = list(base.c)
        counts = {"eligible": 0, "disconnected": 0, "verified": 0, "failed": 0,
                  "errors_by_type": {}, "errors_by_reason": {}, "failures_by_owner": {}}
        report["categories"][kind] = counts
        inventory_query = select(func.count()).select_from(base)
        if owner_id is not None:
            inventory_query = inventory_query.where(owner == owner_id)
        total = db.scalar(inventory_query) if progress else None
        if progress:
            progress(f"{kind}: {total} candidates")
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
                    reason = failure_reason(exc)
                    counts["errors_by_reason"][reason] = counts["errors_by_reason"].get(reason, 0) + 1
                    alias = owner_aliases.setdefault(storage_owner, f"owner_{len(owner_aliases) + 1}")
                    group = counts["failures_by_owner"].setdefault(alias, {})
                    group[reason] = group.get(reason, 0) + 1
                    if progress:
                        progress(f"  {kind}: {alias} failed ({reason})")
                finally:
                    if progress:
                        done = counts["eligible"] + counts["disconnected"]
                        progress(f"  {kind}: {done}/{total} examined | {counts['verified']} verified | "
                                 f"{counts['failed']} failed | {monotonic() - started:.0f}s elapsed")
    db.rollback()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--owner-id", type=UUID)
    parser.add_argument("--batch-size", type=int, default=25)
    parser.add_argument("--category", choices=tuple(candidates()))
    parser.add_argument("--quiet", action="store_true", help="Suppress live progress (JSON report remains).")
    args = parser.parse_args()
    if args.apply and settings.environment.strip().lower() in ("prod", "production"):
        if os.getenv("CONTENT_MIGRATION_ALLOW_PRODUCTION", "false").strip().lower() != "true":
            parser.error("Production migration requires CONTENT_MIGRATION_ALLOW_PRODUCTION=true.")
        print(
            "WARNING: Production content migration explicitly enabled. "
            "Existing database copies will be preserved.",
            file=sys.stderr,
            flush=True,
        )
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        result = migrate(db, apply=args.apply, owner_id=args.owner_id, batch_size=args.batch_size,
                         category=args.category, progress=None if args.quiet else
                         lambda message: print(message, file=sys.stderr, flush=True))
    print(json.dumps(result, indent=2))
    return 2 if any(x["failed"] for x in result["categories"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
