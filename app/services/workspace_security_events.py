"""Optional durable audit sink. Never persist arbitrary request or provider data."""
import logging
from uuid import UUID

logger = logging.getLogger("docsbee.security.persistence")
_ALLOWED = {
    "ai_security": {"operation": {"document_format", "template_format", "template_analysis", "case_template_analysis", "system_translation", "policy_update"},
                    "status": {"allowed", "denied", "enabled", "disabled", "submitted", "response", "failed"}},
    "document_export": {"operation": {"pdf", "docx", "permission_update", "pdf_export", "docx_export"},
                        "outcome": {"authorized", "denied", "failed", "granted", "revoked"}},
}

def identifier(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None

def sanitized(event):
    category = event.get("event")
    if category not in _ALLOWED or not identifier(event.get("account_id")):
        return None
    result = {}
    for key, allowed in _ALLOWED[category].items():
        value = event.get(key)
        if not isinstance(value, str) or value not in allowed:
            return None
        result[key] = value
    for key in ("actor_id", "document_id", "target_id"):
        if key in event:
            result[key] = identifier(event[key])
    return category, UUID(identifier(event["account_id"])), result

def persist_event(event):
    from app.core.config import settings
    if not settings.workspace_security_events_enabled:
        return
    data = sanitized(event)
    if data is None:
        return
    try:
        from app.db.session import SessionLocal
        from app.models.security_event import SecurityEvent
        category, account_id, metadata = data
        with SessionLocal() as db:
            db.add(SecurityEvent(category=category, account_id=account_id, metadata_json=metadata))
            db.commit()
    except Exception:
        # Keep the original structured log and authorization decision.
        logger.error("Workspace security event persistence failed")
