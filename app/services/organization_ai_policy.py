"""Opt-out AI policy lookup; account identity must come from authorized server context."""
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from app.models.organization_ai_policy import OrganizationAIPolicy


def ai_policy_source(db, account_id):
    if account_id is None:
        return "invalid_account"
    try:
        account_id = UUID(str(account_id))
    except (TypeError, ValueError):
        return "invalid_account"
    value = db.scalar(select(OrganizationAIPolicy.external_ai_enabled)
                      .where(OrganizationAIPolicy.account_id == account_id))
    if value is None:
        return "default_enabled"
    return "admin_enabled" if value is True else "admin_disabled"


def external_ai_allowed(db, account_id):
    return ai_policy_source(db, account_id) in {"default_enabled", "admin_enabled"}


def require_external_ai_consent(db, account_id):
    source = ai_policy_source(db, account_id)
    if source not in {"default_enabled", "admin_enabled"}:
        raise HTTPException(status_code=403, detail="External AI processing requires organization consent.")
    return source
