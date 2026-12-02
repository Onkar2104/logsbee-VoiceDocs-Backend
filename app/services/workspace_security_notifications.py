"""Durable administrator notifications; no confidential content in messages."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from app.core.config import settings
from app.models.security_event import SecurityEvent
from app.integrations.logsbee.client import logsbee_client
from app.services.payment_email import _send_email, email_provider_ready

def alert_kind(category, metadata):
    operation = metadata.get("operation")
    if category == "ai_security":
        status = metadata.get("status")
        if operation == "policy_update" and status in ("enabled", "disabled"):
            return "AI privacy policy changed"
        if status == "denied":
            return "Unauthorized AI operation denied"
    if category == "document_export" and metadata.get("outcome") == "denied":
        return "Unauthorized document export denied"
    return None

def run_cycle(db, *, dry_run=True):
    """Process recent events with durable per-recipient delivery state."""
    if not dry_run and not settings.workspace_security_alerts_enabled:
        raise RuntimeError("Workspace security alerts disabled")
    if not dry_run and not email_provider_ready():
        raise RuntimeError("Security email provider unavailable")
    from app.models.workspace_security_delivery import WorkspaceSecurityDelivery
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=1)
    rows = db.scalars(select(SecurityEvent).where(
        SecurityEvent.created_at >= cutoff,
        SecurityEvent.notification_processed.is_(False)
    ).order_by(SecurityEvent.created_at, SecurityEvent.id).limit(100)).all()
    counts = {"eligible": 0, "sent": 0, "failed": 0, "skipped": 0}
    for row in rows:
        kind = alert_kind(row.category, row.metadata_json)
        if not kind:
            if not dry_run:
                row.notification_processed = True
                db.commit()
            continue
        counts["eligible"] += 1
        if dry_run:
            continue
        try:
            recipients = logsbee_client.get_security_admins(row.account_id)
        except Exception:
            counts["failed"] += 1
            continue
        # Reconcile pending deliveries against the latest authorized recipients.
        # A removed administrator must not keep a pending delivery indefinitely.
        current_ids = {uid for uid, _ in recipients}
        outstanding = db.scalars(select(WorkspaceSecurityDelivery).where(
            WorkspaceSecurityDelivery.event_id == row.id,
            WorkspaceSecurityDelivery.status == "pending"
        )).all()
        for delivery in outstanding:
            if delivery.user_id not in current_ids:
                delivery.status = "skipped"
                counts["skipped"] += 1
        db.commit()
        pending = False
        for uid, email in recipients:
            delivery = db.scalar(select(WorkspaceSecurityDelivery).where(
                WorkspaceSecurityDelivery.event_id == row.id,
                WorkspaceSecurityDelivery.user_id == uid))
            if delivery and delivery.status != "pending":
                continue
            if delivery is None:
                recent = db.scalar(select(WorkspaceSecurityDelivery.id).where(
                    WorkspaceSecurityDelivery.account_id == row.account_id,
                    WorkspaceSecurityDelivery.user_id == uid,
                    WorkspaceSecurityDelivery.kind == kind,
                    WorkspaceSecurityDelivery.created_at >= now - timedelta(hours=1),
                    WorkspaceSecurityDelivery.status.in_(("sent", "pending", "uncertain"))
                ).limit(1))
                if recent:
                    counts["skipped"] += 1
                    continue
                delivery = WorkspaceSecurityDelivery(event_id=row.id, account_id=row.account_id,
                    user_id=uid, kind=kind, status="pending", attempts=0, next_attempt_at=now)
                db.add(delivery)
                db.commit()
            if delivery.next_attempt_at.replace(tzinfo=timezone.utc) > now:
                pending = True
                continue
            # Claim before network I/O; a crash or ambiguous provider result
            # must not cause an automatic duplicate email.
            delivery.status = "uncertain"
            delivery.attempts += 1
            db.commit()
            try:
                current = dict(logsbee_client.get_security_admins(row.account_id))
            except Exception:
                delivery.status = "failed" if delivery.attempts >= 5 else "pending"
                delivery.next_attempt_at = now + timedelta(minutes=2 ** delivery.attempts)
                pending = delivery.status == "pending" or pending
                counts["failed"] += 1
                db.commit()
                continue
            if current.get(uid) != email:
                delivery.status = "skipped"
                counts["skipped"] += 1
                db.commit()
                continue
            try:
                _send_email(email, "DocsBee", "Workspace security alert",
                    kind + ". Review Workspace activity in DocsBee Security & Privacy.")
                delivery.status = "sent"
                counts["sent"] += 1
            except Exception:
                # Provider acceptance is ambiguous; avoid duplicate sends.
                counts["failed"] += 1
            db.commit()
        row.notification_processed = not pending
        db.commit()
    return counts
