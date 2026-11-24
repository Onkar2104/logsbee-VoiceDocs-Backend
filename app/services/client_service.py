import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.models.client import Client, ClientAssignment
from app.repositories.client_repository import ClientRepository


class ClientService:
    @staticmethod
    def require_permission(user, permission):
        if not user.account_id or not user.account or user.account.id != user.account_id or not user.account.is_active or user.account.is_deleted:
            raise HTTPException(403, "Active organization membership is required.")
        admin = bool(user.role and user.role.is_system_role and user.role.name.strip().lower() == "admin")
        if not admin and permission not in user.permission_codes:
            raise HTTPException(403, "Permission denied.")
        return uuid.UUID(user.account_id), uuid.UUID(user.id), admin

    @classmethod
    def get_visible(cls, db, user, client_id, permission="clients.view", lock=False):
        account_id, user_id, admin = cls.require_permission(user, permission)
        client = ClientRepository.get_visible(db, account_id, user_id, admin, client_id, lock)
        if client is None:
            raise HTTPException(404, "Client not found.")
        return client

    @staticmethod
    def commit(db):
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == "uq_clients_account_phone":
                raise HTTPException(409, "A client with this phone number already exists in your organization.") from exc
            raise

    @classmethod
    def create(cls, db, user, data):
        account_id, user_id, admin = cls.require_permission(user, "clients.create")
        client = Client(id=uuid.uuid4(), account_id=account_id, created_by=user_id, **data.model_dump())
        db.add(client)
        if not admin:
            # Flush parent first because these models have no ORM relationship.
            try:
                db.flush()
            except IntegrityError as exc:
                db.rollback()
                if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == "uq_clients_account_phone":
                    raise HTTPException(409, "A client with this phone number already exists in your organization.") from exc
                raise
            db.add(ClientAssignment(account_id=account_id, client_id=client.id, user_id=user_id, assigned_by=user_id))
        cls.commit(db)
        db.refresh(client)
        return client

    @classmethod
    def list(cls, db, user, page, page_size, search, archived):
        account_id, user_id, admin = cls.require_permission(user, "clients.view")
        items, total = ClientRepository.list_visible(db, account_id, user_id, admin, page, page_size, search, archived)
        pages = (total + page_size - 1) // page_size
        return {"items": items, "pagination": {"page": page, "page_size": page_size,
                "total_records": total, "total_pages": pages, "has_next": page < pages,
                "has_previous": page > 1}}

    @classmethod
    def update(cls, db, user, client_id, data):
        client = cls.get_visible(db, user, client_id, "clients.update", lock=True)
        if client.is_archived:
            raise HTTPException(409, "Restore the client before editing.")
        for key, value in data.model_dump(exclude_unset=True).items():
            setattr(client, key, value)
        client.updated_by = uuid.UUID(user.id)
        cls.commit(db)
        db.refresh(client)
        return client

    @classmethod
    def set_archived(cls, db, user, client_id, archived):
        client = cls.get_visible(db, user, client_id, "clients.archive", lock=True)
        if client.is_archived != archived:
            client.is_archived = archived
            client.archived_at = datetime.now(timezone.utc) if archived else None
            client.archived_by = uuid.UUID(user.id) if archived else None
            client.updated_by = uuid.UUID(user.id)
        cls.commit(db)
        db.refresh(client)
        return client
