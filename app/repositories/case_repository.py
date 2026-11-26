from sqlalchemy import or_, exists
from app.models.client import ClientCase, CaseAssignment, ClientAssignment


class CaseRepository:
    @staticmethod
    def get(db, account_id, case_id):
        return db.query(ClientCase).filter(
            ClientCase.account_id == account_id, ClientCase.id == case_id
        ).one_or_none()

    @staticmethod
    def list(db, client, page, page_size, search, status, archived, user_id=None, account_id=None):
        query = db.query(ClientCase).filter(
            ClientCase.account_id == (client.account_id if client else account_id),
        )
        if client:
            query = query.filter(ClientCase.client_id == client.id)
        if user_id is not None:
            query = query.filter(or_(
                exists().where(ClientAssignment.account_id == ClientCase.account_id, ClientAssignment.client_id == ClientCase.client_id, ClientAssignment.user_id == user_id),
                exists().where(CaseAssignment.account_id == ClientCase.account_id, CaseAssignment.case_id == ClientCase.id, CaseAssignment.user_id == user_id),
            ))
        if archived != "all":
            query = query.filter(ClientCase.is_archived.is_(archived == "archived"))
        if status:
            query = query.filter(ClientCase.status == status)
        if search and search.strip():
            term = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{term}%"
            query = query.filter(or_(*[
                column.ilike(pattern, escape="\\") for column in (
                    ClientCase.case_title, ClientCase.case_number, ClientCase.case_type,
                    ClientCase.court_name, ClientCase.description,
                )
            ]))
        total = query.count()
        items = query.order_by(ClientCase.created_at.desc(), ClientCase.id.desc()).offset(
            (page - 1) * page_size
        ).limit(page_size).all()
        return items, total
