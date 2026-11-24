import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies.current_user import get_current_user
from app.db.session import get_db
from app.schemas.client import ClientCreate, ClientUpdate, ClientResponse, ClientListResponse
from app.schemas.logsbee import LogsbeeUserContext
from app.services.client_service import ClientService

router = APIRouter(prefix="/clients", tags=["Clients"])


@router.post("/", response_model=ClientResponse, status_code=201)
def create_client(data: ClientCreate, db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    return ClientService.create(db, user, data)


@router.get("/", response_model=ClientListResponse)
def list_clients(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100),
                 search: str | None = Query(None, max_length=255),
                 archived: Literal["active", "archived", "all"] = "active",
                 db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    return ClientService.list(db, user, page, page_size, search, archived)


@router.get("/{client_id}", response_model=ClientResponse)
def get_client(client_id: uuid.UUID, db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    return ClientService.get_visible(db, user, client_id)


@router.patch("/{client_id}", response_model=ClientResponse)
def update_client(client_id: uuid.UUID, data: ClientUpdate, db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    return ClientService.update(db, user, client_id, data)


@router.post("/{client_id}/archive", response_model=ClientResponse)
def archive_client(client_id: uuid.UUID, db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    return ClientService.set_archived(db, user, client_id, True)


@router.post("/{client_id}/restore", response_model=ClientResponse)
def restore_client(client_id: uuid.UUID, db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    return ClientService.set_archived(db, user, client_id, False)
