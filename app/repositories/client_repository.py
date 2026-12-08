from sqlalchemy import case, exists, func, or_
import re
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
        ranking = []
        if search and search.strip():
            term = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{term}%"
            phone_term = re.sub(r"[\s().-]", "", search.strip())
            full_name = Client.first_name + " " + Client.last_name
            fields = (Client.first_name, Client.last_name, full_name, Client.email)
            partial = or_(*(field.ilike(pattern, escape="\\") for field in fields),
                          Client.phone_number.ilike(f"%{phone_term}%", escape="\\"))
            raw = search.strip()
            names = (Client.first_name, Client.last_name, full_name)
            exact = or_(*(func.lower(field) == raw.lower() for field in fields),
                        Client.phone_number.ilike(f"%{phone_term}", escape="\\"))
            if db.get_bind().dialect.name == "postgresql" and len(raw) >= 3 and not any(c.isdigit() or c == "@" for c in raw):
                fuzzy = or_(*(field.bool_op("%", precedence=5)(raw) for field in names))
                query = query.filter(or_(partial, fuzzy))
                ranking = [case((exact, 0), (partial, 1), else_=2), func.greatest(*(func.similarity(field, raw) for field in names)).desc()]
            else:
                query = query.filter(partial)
                ranking = [case((exact, 0), else_=1)]
        total = query.count()
        items = query.order_by(*ranking, Client.updated_at.desc(), Client.id.desc()).offset(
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
