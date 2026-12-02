"""Read-only organization administrator security activity."""
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies.current_user import get_current_user
from app.api.routes.organization_ai_policy import organization_context
from app.core.config import settings
from app.db.session import get_db
from app.models.security_event import SecurityEvent
from app.schemas.logsbee import LogsbeeUserContext

router = APIRouter(prefix="/organization/security", tags=["Organization security"])

@router.get("/activity")
def list_security_activity(
    response: Response,
    page: int = Query(1, ge=1, le=100000),
    category: Literal["ai_security", "document_export"] | None = None,
    db: Session = Depends(get_db),
    user: LogsbeeUserContext = Depends(get_current_user),
):
    account, _, admin = organization_context(user)
    if not admin:
        raise HTTPException(403, "Organization administrator required.")
    response.headers["Cache-Control"] = "no-store"
    page_size = 10
    if not settings.workspace_security_events_enabled:
        raise HTTPException(503, "Workspace security activity is not enabled.")
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.workspace_security_retention_days)
    filters = [SecurityEvent.account_id == account, SecurityEvent.created_at >= cutoff]
    if category is not None:
        filters.append(SecurityEvent.category == category)
    total = db.scalar(select(func.count(SecurityEvent.id)).where(*filters))
    rows = db.scalars(select(SecurityEvent).where(*filters)
        .order_by(SecurityEvent.created_at.desc(), SecurityEvent.id.desc())
        .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [{"id": str(row.id), "category": row.category,
                       "created_at": row.created_at, "metadata": row.metadata_json}
                      for row in rows],
            "pagination": {"page": page, "page_size": page_size, "total_records": total,
                           "total_pages": (total + page_size - 1) // page_size,
                           "has_next": page * page_size < total, "has_previous": page > 1},
            "retention_days": settings.workspace_security_retention_days}
