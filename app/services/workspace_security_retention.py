"""Bounded retention of workspace security metadata only."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import delete, func, select
from app.core.config import settings
from app.models.security_event import SecurityEvent

def cleanup_security_events(db, *, dry_run=True):
    days = settings.workspace_security_retention_days
    if days < 1:
        raise ValueError("Invalid security retention period")
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    expired = SecurityEvent.created_at < cutoff
    if dry_run:
        return {"dry_run": True, "eligible": db.scalar(select(func.count(SecurityEvent.id)).where(expired))}
    if not settings.workspace_security_cleanup_enabled:
        raise RuntimeError("Workspace security cleanup disabled")
    ids = select(SecurityEvent.id).where(expired).order_by(SecurityEvent.created_at, SecurityEvent.id).limit(1000)
    result = db.execute(delete(SecurityEvent).where(SecurityEvent.id.in_(ids), expired))
    db.commit()
    return {"dry_run": False, "deleted": result.rowcount}
