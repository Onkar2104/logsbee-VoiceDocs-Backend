from sqlalchemy import exists, or_
from app.models.client import Client, ClientAssignment, CaseAssignment


class ClientRepository:
    @staticmethod
    def scoped_query(db, account_id, user_id, is_admin):
        query = db.query(Client).filter(Client.account_id == account_id)
        if not is_admin:
            query = query.filter(or_(exists().where(
                ClientAssignment.account_id == account_id,
                ClientAssignment.client_id == Client.id,
                ClientAssignment.user_id == user_id,
            ), exists().where(CaseAssignment.account_id == account_id, CaseAssignment.client_id == Client.id, CaseAssignment.user_id == user_id)))
        return query

    @classmethod
    def get_visible(cls, db, account_id, user_id, is_admin, client_id, lock=False):
        query = cls.scoped_query(db, account_id, user_id, is_admin).filter(Client.id == client_id)
        if lock:
            query = query.populate_existing().with_for_update()
        return query.one_or_none()

    @classmethod
    def list_visible(cls, db, account_id, user_id, is_admin, page, page_size, search, archived):
        query = cls.scoped_query(db, account_id, user_id, is_admin)
        if archived != "all":
            query = query.filter(Client.is_archived.is_(archived == "archived"))
        if search and search.strip():
            term = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{term}%"
            query = query.filter(or_(
                Client.first_name.ilike(pattern, escape="\\"),
                Client.last_name.ilike(pattern, escape="\\"),
                (Client.first_name + " " + Client.last_name).ilike(pattern, escape="\\"),
                Client.email.ilike(pattern, escape="\\"),
                Client.phone_number.ilike(pattern, escape="\\"),
            ))
        total = query.count()
        items = query.order_by(Client.created_at.desc(), Client.id.desc()).offset(
            (page - 1) * page_size
        ).limit(page_size).all()
        return items, total


    @staticmethod
    def assignment_query(db, client):
        return db.query(ClientAssignment).filter(
            ClientAssignment.account_id == client.account_id,
            ClientAssignment.client_id == client.id,
        )

    @classmethod
    def get_assignment(cls, db, client, user_id):
        return cls.assignment_query(db, client).filter(
            ClientAssignment.user_id == user_id
        ).one_or_none()

    @classmethod
    def list_assignments(cls, db, client, page, page_size):
        query = cls.assignment_query(db, client)
        total = query.count()
        items = query.order_by(
            ClientAssignment.assigned_at.desc(), ClientAssignment.id.desc()
        ).offset((page - 1) * page_size).limit(page_size).all()
        return items, total
