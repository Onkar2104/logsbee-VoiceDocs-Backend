"""Fail-closed consent lookup; account identity must come from authorized server context."""
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from app.models.organization_ai_policy import OrganizationAIPolicy


def external_ai_allowed(db, account_id):
    if account_id is None:
        return False
    try:
        account_id = UUID(str(account_id))
    except (TypeError, ValueError):
        return False
    return db.scalar(select(OrganizationAIPolicy.external_ai_enabled)
                     .where(OrganizationAIPolicy.account_id == account_id)) is True


def require_external_ai_consent(db, account_id):
    if not external_ai_allowed(db, account_id):
        raise HTTPException(status_code=403, detail="External AI processing requires organization consent.")
