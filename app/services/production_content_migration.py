"""Explicit production-only staging; never invoke fallback cleanup.

The original development migration CLI remains restricted. Run this command
only in a maintenance window, against a verified production database backup.
"""
import argparse
import json
import sys

from sqlalchemy import text

from app.core.config import settings
from app.services.content_storage_migration import candidates, migrate

TARGET_REVISION = "0042_workspace_security_events"


def verify_target(db, *, host, database, apply=False,
                  backup_confirmed=False, maintenance_confirmed=False):
    if settings.environment.strip().lower() not in ("prod", "production"):
        raise RuntimeError("Production staging requires a production environment.")
    url = db.get_bind().url
    if (url.get_backend_name() != "postgresql" or not host or not database
            or url.host != host or url.database != database
            or url.host in ("localhost", "127.0.0.1", "::1")
            or any(key in url.query for key in ("host", "hostaddr", "dbname", "service", "options"))):
        raise RuntimeError("Production connection does not match the confirmed host and database.")
    if apply:
        if not backup_confirmed or not maintenance_confirmed:
            raise RuntimeError("Verified backup and maintenance window confirmation required.")
        if any((settings.cron_enabled, settings.verified_content_cleanup_enabled,
                settings.content_expiration_apply_enabled, settings.trash_cleanup_apply_enabled)):
            raise RuntimeError("Disable CRON and all destructive cleanup flags before staging.")
    actual_database, schema = db.execute(text("SELECT current_database(), current_schema()")).one()
    if actual_database != database or schema != "public":
        raise RuntimeError("Connected database or schema does not match confirmation.")
    revisions = db.execute(text("SELECT version_num FROM public.alembic_version")).scalars().all()
    db.rollback()
    if revisions != [TARGET_REVISION]:
        raise RuntimeError("Upgrade and verify the expected Alembic revision first.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-host", required=True)
    parser.add_argument("--confirm-database", required=True)
    parser.add_argument("--backup-confirmed", action="store_true")
    parser.add_argument("--maintenance-confirmed", action="store_true")
    parser.add_argument("--category", choices=tuple(candidates()))
    parser.add_argument("--batch-size", type=int, default=10)
    args = parser.parse_args()
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        verify_target(db, host=args.confirm_host, database=args.confirm_database,
                      apply=args.apply, backup_confirmed=args.backup_confirmed,
                      maintenance_confirmed=args.maintenance_confirmed)
        report = migrate(db, apply=args.apply, category=args.category,
                         batch_size=args.batch_size,
                         progress=lambda message: print(message, file=sys.stderr, flush=True))
    print(json.dumps(report, indent=2))
    return 2 if any(category["failed"] for category in report["categories"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
