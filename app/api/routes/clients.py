import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.dependencies.current_user import get_current_user, get_access_token
from app.db.session import get_db
from app.schemas.client import ClientCreate, ClientUpdate, ClientResponse, ClientListResponse, ClientAssignmentCreate, ClientAssignmentResponse, ClientAssignmentListResponse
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


@router.get("/{client_id}/assignments", response_model=ClientAssignmentListResponse)
def list_assignments(client_id: uuid.UUID, page: int = Query(1, ge=1),
                     page_size: int = Query(10, ge=1, le=100),
                     db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    return ClientService.list_assignments(db, user, client_id, page, page_size)


@router.post("/{client_id}/assignments", response_model=ClientAssignmentResponse, status_code=201)
def assign_user(client_id: uuid.UUID, data: ClientAssignmentCreate,
                db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user),
                access_token: str = Depends(get_access_token)):
    return ClientService.assign_user(db, user, client_id, data.user_id, access_token)


@router.delete("/{client_id}/assignments/{user_id}", status_code=204, response_class=Response)
def remove_assignment(client_id: uuid.UUID, user_id: uuid.UUID,
                      db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    ClientService.remove_assignment(db, user, client_id, user_id)
    return Response(status_code=204)


@router.get("/{client_id}/documents")
def list_client_documents(client_id: uuid.UUID, page: int = Query(1, ge=1),
                          page_size: int = Query(10, ge=1, le=100),
                          db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    from app.services.document_association_service import DocumentAssociationService
    return DocumentAssociationService.list(db, user, client_id, None, page, page_size)


@router.get("/{client_id}/summary")
def client_summary(client_id: uuid.UUID, db: Session = Depends(get_db),
                   user: LogsbeeUserContext = Depends(get_current_user)):
    from app.services.case_service import CaseService
    from app.services.document_association_service import DocumentAssociationService
    from fastapi import HTTPException
    ClientService.get_visible(db, user, client_id)
    result = {"total_cases": None, "active_cases": None, "documents": None}
    try:
        result["total_cases"] = CaseService.list(db, user, client_id, 1, 1, None, None, "all")["pagination"]["total_records"]
        result["active_cases"] = CaseService.list(db, user, client_id, 1, 1, None, "active", "active")["pagination"]["total_records"]
    except HTTPException as exc:
        if exc.status_code not in (403, 404):
            raise
    result["documents"] = DocumentAssociationService.list(db, user, client_id, None, 1, 1)["pagination"]["total_records"]
    return result
