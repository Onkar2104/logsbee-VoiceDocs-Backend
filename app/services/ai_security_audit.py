"""Emit structured AI security events to the application log."""
import json
import logging
from datetime import datetime, timezone
from uuid import UUID

logger = logging.getLogger("docsbee.security.ai")
OPERATIONS = {"document_format", "template_format", "template_analysis", "case_template_analysis", "system_translation", "policy_update"}
STATUSES = {"allowed", "denied", "enabled", "disabled", "submitted", "response", "failed"}
MODELS = {"gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"}


def _uuid(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def emit_ai_event(operation, status, *, account_id=None, actor_id=None, model=None,
                  http_status=None, duration_ms=None, policy_source=None):
    if operation not in OPERATIONS or status not in STATUSES:
        raise ValueError("Unsupported AI security event")
    event = {
        "event": "ai_security",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "operation": operation, "status": status,
        "policy_source": policy_source if policy_source in ("default_enabled", "admin_enabled", "admin_disabled") else None,
        "account_id": _uuid(account_id), "actor_id": _uuid(actor_id),
        "model": model if model in MODELS else None,
        "http_status": http_status if type(http_status) is int and 100 <= http_status <= 599 else None,
        "duration_ms": duration_ms if type(duration_ms) is int and duration_ms >= 0 else None,
    }
    logger.info("%s", json.dumps(event, separators=(",", ":")))
    from app.services.workspace_security_events import persist_event
    persist_event(event)


class AuditedConsent:
    """Bind audit identity to a server-authorized consent callback."""
    def __init__(self, check, operation, account_id, actor_id):
        self.check = check
        self.operation = operation
        self.account_id = account_id
        self.actor_id = actor_id

    def event(self, status, **metadata):
        emit_ai_event(self.operation, status, account_id=self.account_id,
                      actor_id=self.actor_id, **metadata)

    def __call__(self):
        from fastapi import HTTPException
        try:
            source = self.check()
        except HTTPException as exc:
            self.event("denied" if exc.status_code == 403 else "failed",
                       http_status=exc.status_code)
            raise
        except Exception:
            self.event("failed")
            raise
        self.event("allowed", policy_source=source)


def audited_post(post, consent_check, model, url, **kwargs):
    """Check consent just before sending; log transport outcome, not body."""
    from time import monotonic
    if not callable(consent_check):
        from fastapi import HTTPException
        raise HTTPException(403, "External AI processing requires an authorized organization policy check.")
    consent_check()
    audit = consent_check if isinstance(consent_check, AuditedConsent) else None
    if audit is not None:
        audit.event("submitted", model=model)
    start = monotonic()
    try:
        response = post(url, **kwargs)
    except Exception:
        if audit is not None:
            audit.event("failed", model=model, duration_ms=int((monotonic()-start)*1000))
        raise
    if audit is not None:
        code = response.status_code
        audit.event("response" if 200 <= code < 300 else "failed", model=model,
                    http_status=code, duration_ms=int((monotonic()-start)*1000))
    return response
