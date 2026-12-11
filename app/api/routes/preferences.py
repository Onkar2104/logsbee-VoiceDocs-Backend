from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.api.dependencies.current_user import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.schemas.logsbee import LogsbeeUserContext
from app.models.user_preferences import UserPreferences
from app.models.user_settings import UserSettings
from app.models.account_ai_preferences import AccountAiPreferences
from app.services.client_service import ClientService

router = APIRouter(prefix="/preferences", tags=["User preferences"])


class PreferencesUpdate(BaseModel):
    transcription_language: str | None = Field(
        default=None,
        min_length=2,
        max_length=12,
        pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]+)?$",
    )
    default_language: str | None = Field(
        default=None,
        min_length=2,
        max_length=12,
        pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]+)?$",
    )
    automatic_backup_enabled: bool | None = None
    jurisdiction_country: str | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        pattern=r"^[A-Z]{2}$",
    )


def _get_or_create(db: Session, user_id):
    settings_row = db.query(UserSettings).filter(UserSettings.user_id == user_id).first()
    if settings_row is None:
        legacy = db.query(UserPreferences).filter(UserPreferences.user_id == user_id).first()
        settings_row = UserSettings(
            user_id=user_id,
            default_language=legacy.transcription_language if legacy else "en",
            automatic_backup_enabled=True,
            jurisdiction_country="IN",
        )
        db.add(settings_row)
        db.commit()
        db.refresh(settings_row)
    return settings_row


def _serialize(row: UserSettings):
    return {
        "default_language": row.default_language,
        "transcription_language": row.default_language,
        "automatic_backup_enabled": row.automatic_backup_enabled,
        "jurisdiction_country": row.jurisdiction_country or "IN",
        "transcription_provider": settings.transcription_provider.strip().lower(),
    }


@router.get("/")
def get_preferences(
    db: Session = Depends(get_db),
    user: LogsbeeUserContext = Depends(get_current_user),
):
    row = _get_or_create(db, user.id)
    return _serialize(row)


@router.put("/")
def update_preferences(
    payload: PreferencesUpdate,
    db: Session = Depends(get_db),
    user: LogsbeeUserContext = Depends(get_current_user),
):
    row = _get_or_create(db, user.id)
    language = payload.default_language or payload.transcription_language
    if language:
        row.default_language = language
    if payload.automatic_backup_enabled is not None:
        row.automatic_backup_enabled = payload.automatic_backup_enabled
    if payload.jurisdiction_country is not None:
        row.jurisdiction_country = payload.jurisdiction_country
    db.commit()
    db.refresh(row)
    return _serialize(row)


def ai_processing_response(db, account_id):
    row = db.get(AccountAiPreferences, account_id)
    return {"external_processing_enabled": bool(row and row.external_processing_enabled)}


@router.get("/ai-processing")
def get_ai_processing_preference(
    db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user),
):
    account_id, _, _ = ClientService.require_permission(user, "documents.view")
    return ai_processing_response(db, account_id)


@router.put("/ai-processing")
def update_ai_processing_preference(
    payload: dict, db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user),
):
    account_id, actor_id, admin = ClientService.require_permission(user, "documents.view")
    if not admin:
        raise HTTPException(403, "Organization administrator required.")
    if not isinstance(payload, dict) or set(payload) != {"external_processing_enabled"} or not isinstance(payload["external_processing_enabled"], bool):
        raise HTTPException(422, "Choose whether external AI processing is enabled.")
    values = {"external_processing_enabled": payload["external_processing_enabled"],
              "updated_by": actor_id, "updated_at": datetime.now(timezone.utc)}
    insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
    statement = insert(AccountAiPreferences).values(account_id=account_id, **values)
    statement = statement.on_conflict_do_update(
        index_elements=["account_id"], set_=values,
    )
    db.execute(statement)
    db.commit()
    return ai_processing_response(db, account_id)
