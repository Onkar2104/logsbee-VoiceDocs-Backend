"""Metadata only: never access external content when rendering lists."""
from datetime import timedelta


def storage_fields(row, *, system=False):
    expired = getattr(row, "content_expired_at", None)
    started = getattr(row, "fallback_created_at", None)
    digest = getattr(row, "canonical_content_sha256", None)
    remote = getattr(row, "canonical_drive_file_id", None)
    repository = getattr(row, "repository_content_path", None)
    if expired is not None:
        status = "expired"
    elif system:
        status = "repository" if repository and digest else "legacy"
    elif digest and remote:
        status = "drive" if started is None else "verified"
    elif getattr(row, "backup_status", None) == "backed_up":
        status = "legacy"
    else:
        status = "pending"
    return {"storage_status": status, "fallback_created_at": started,
            "content_expired_at": expired,
            "retention_expires_at": started + timedelta(days=15) if started and status == "pending" else None}
