"""Externally triggered jobs; disabled by default."""
import hmac

from fastapi import APIRouter, Header, HTTPException
from sqlalchemy import text

from app.core.config import settings
from app.db.session import engine, SessionLocal
from app.services.document_service import DocumentService

router = APIRouter(prefix="/internal/jobs", tags=["Internal jobs"])
LOCKS = {"trash-cleanup": 81462301, "payment-reminders": 81462302, "backup": 81462303, "expire-content": 81462303, "retention-notifications": 81462305}


@router.post("/{job}", include_in_schema=False)
def run_job(job: str, authorization: str = Header(default="")):
    if not settings.cron_enabled:
        raise HTTPException(503, "Scheduled jobs disabled.")
    if len(settings.cron_secret) < 32 or not hmac.compare_digest(
            authorization.encode(), ("Bearer " + settings.cron_secret).encode()):
        raise HTTPException(401, "Invalid job credentials.")
    enabled = {
        "backup": settings.cron_backup_enabled,
        "retention-notifications": settings.cron_expiration_notifications_enabled,
        "expire-content": settings.cron_content_expiration_enabled,
        "trash-cleanup": settings.cron_trash_cleanup_enabled,
        "payment-reminders": settings.cron_payment_reminders_enabled and settings.payment_reminder_worker_enabled,
    }
    if job not in enabled:
        raise HTTPException(404, "Unknown scheduled job.")
    if not enabled[job]:
        raise HTTPException(503, "Scheduled job disabled.")
    # Use a separate connection to retain the session lock across worker commits.
    with engine.connect() as lock_connection:
        acquired = lock_connection.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCKS[job]}).scalar()
        if not acquired:
            return {"status": "already_running", "job": job}
        try:
            if job == "trash-cleanup":
                with SessionLocal() as db:
                    result = DocumentService.purge_expired_trash(db)
            elif job == "expire-content":
                from app.services.content_retention_worker import expire_unbacked_content
                with SessionLocal() as db:
                    result = expire_unbacked_content(db, dry_run=not settings.content_expiration_apply_enabled)
            elif job == "retention-notifications":
                from app.services.content_retention_notices import generate_retention_notices
                with SessionLocal() as db:
                    result = generate_retention_notices(db)
            elif job == "backup":
                from app.services.content_backup_worker import run_backup
                with SessionLocal() as db:
                    result = run_backup(db)
                    if settings.verified_content_cleanup_enabled:
                        from app.services.verified_content_cleanup import run_verified_cleanup
                        result['verified_cleanup'] = run_verified_cleanup(db, dry_run=False)
            else:
                from app.services.reminder_worker import run_once
                run_once()
                result = {}
            return {"status": "finished", "job": job, "result": result}
        finally:
            try:
                lock_connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCKS[job]})
                lock_connection.commit()
            except Exception:
                lock_connection.invalidate()
                raise
