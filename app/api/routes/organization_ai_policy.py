"""Organization-scoped AI consent management."""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.dependencies.current_user import get_current_user
from app.db.session import get_db
from app.services.ai_security_audit import emit_ai_event
from app.models.organization_ai_policy import OrganizationAIPolicy
from app.schemas.logsbee import LogsbeeUserContext

router = APIRouter(prefix="/organization/ai-policy", tags=["Organization AI privacy"])


class AIPolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    external_ai_enabled: StrictBool


def organization_context(user):
    if (not user.is_email_verified or not user.account_id or not user.account
            or user.account.id != user.account_id or not user.account.is_active
            or user.account.is_deleted):
        raise HTTPException(403, "Verified active organization membership is required.")
    try:
        account, actor = UUID(user.account_id), UUID(user.id)
    except (ValueError, TypeError):
        raise HTTPException(403, "Invalid organization membership.") from None
    admin = bool(user.role and user.role.is_system_role
                 and user.role.name.strip().lower() == "admin")
    return account, actor, admin


@router.get("/")
def get_policy(db: Session = Depends(get_db),
               user: LogsbeeUserContext = Depends(get_current_user)):
    account, _, admin = organization_context(user)
    row = db.get(OrganizationAIPolicy, account)
    return {"external_ai_enabled": row.external_ai_enabled if row else True,
            "policy_source": ("admin_enabled" if row.external_ai_enabled else "admin_disabled") if row else "default_enabled",
            "updated_at": row.updated_at if row else None,
            "can_manage": admin}


@router.put("/")
def update_policy(payload: AIPolicyUpdate, db: Session = Depends(get_db),
                  user: LogsbeeUserContext = Depends(get_current_user)):
    account, actor, admin = organization_context(user)
    if not admin:
        emit_ai_event("policy_update", "denied", account_id=account, actor_id=actor, http_status=403)
        raise HTTPException(403, "Organization administrator required.")
    now = datetime.now(timezone.utc)
    values = {"external_ai_enabled": payload.external_ai_enabled,
              "updated_by": actor, "updated_at": now}
    stmt = insert(OrganizationAIPolicy).values(account_id=account, **values)
    try:
        db.execute(stmt.on_conflict_do_update(
            index_elements=[OrganizationAIPolicy.account_id], set_=values))
        db.commit()
    except Exception:
        db.rollback()
        raise
    emit_ai_event("policy_update", "enabled" if payload.external_ai_enabled else "disabled",
                  account_id=account, actor_id=actor)
    return {"external_ai_enabled": payload.external_ai_enabled,
            "policy_source": "admin_enabled" if payload.external_ai_enabled else "admin_disabled",
            "updated_at": now, "can_manage": True}
