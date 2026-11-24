import uuid
from typing import Literal
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies.current_user import get_current_user, get_access_token
from app.db.session import get_db
from app.schemas.case import CaseCreate, CaseUpdate, CaseResponse, CaseListResponse, CaseStatus
from app.schemas.logsbee import LogsbeeUserContext
from app.services.case_service import CaseService

router = APIRouter(tags=["Cases"])

@router.get("/cases", response_model=CaseListResponse)
def all_cases(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100),
              search: str | None = Query(None, max_length=255), status: CaseStatus | None = None,
              archived: Literal["active", "archived", "all"] = "active",
              db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    from app.services.client_service import ClientService
    from app.repositories.case_repository import CaseRepository
    account_id, user_id, admin = ClientService.require_permission(user, "cases.view")
    items, total = CaseRepository.list(db, None, page, page_size, search, status, archived, None if admin else user_id, account_id)
    return {"items": items, "pagination": {"page": page, "page_size": page_size, "total_records": total,
        "total_pages": (total+page_size-1)//page_size, "has_next": page*page_size<total, "has_previous": page>1}}



@router.post("/clients/{client_id}/cases", response_model=CaseResponse, status_code=201)
def create_case(client_id: uuid.UUID, data: CaseCreate, db: Session = Depends(get_db),
                user: LogsbeeUserContext = Depends(get_current_user)):
    return CaseService.create(db, user, client_id, data)


@router.get("/clients/{client_id}/cases", response_model=CaseListResponse)
def list_cases(client_id: uuid.UUID, page: int = Query(1, ge=1),
               page_size: int = Query(10, ge=1, le=100),
               search: str | None = Query(None, max_length=255),
               status: CaseStatus | None = None,
               archived: Literal["active", "archived", "all"] = "active",
               db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    return CaseService.list(db, user, client_id, page, page_size, search, status, archived)


@router.get("/cases/{case_id}", response_model=CaseResponse)
def get_case(case_id: uuid.UUID, db: Session = Depends(get_db),
             user: LogsbeeUserContext = Depends(get_current_user)):
    return CaseService.get_visible(db, user, case_id)[0]


@router.patch("/cases/{case_id}", response_model=CaseResponse)
def update_case(case_id: uuid.UUID, data: CaseUpdate, db: Session = Depends(get_db),
                user: LogsbeeUserContext = Depends(get_current_user)):
    return CaseService.update(db, user, case_id, data)


@router.post("/cases/{case_id}/archive", response_model=CaseResponse)
def archive_case(case_id: uuid.UUID, db: Session = Depends(get_db),
                 user: LogsbeeUserContext = Depends(get_current_user)):
    return CaseService.set_archived(db, user, case_id, True)


@router.post("/cases/{case_id}/restore", response_model=CaseResponse)
def restore_case(case_id: uuid.UUID, db: Session = Depends(get_db),
                 user: LogsbeeUserContext = Depends(get_current_user)):
    return CaseService.set_archived(db, user, case_id, False)


@router.get("/cases/{case_id}/documents")
def list_case_documents(case_id: uuid.UUID, page: int = Query(1, ge=1),
                        page_size: int = Query(10, ge=1, le=100),
                        db: Session = Depends(get_db), user: LogsbeeUserContext = Depends(get_current_user)):
    from app.services.document_association_service import DocumentAssociationService
    case, _ = CaseService.get_visible(db, user, case_id)
    return DocumentAssociationService.list(db, user, case.client_id, case_id, page, page_size)
