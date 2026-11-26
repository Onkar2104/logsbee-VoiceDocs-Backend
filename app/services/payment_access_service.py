"""Authorization for financial records; never trust client-supplied account IDs."""
from fastapi import HTTPException
from sqlalchemy import and_, or_, exists
from app.models.client import ClientAssignment, CaseAssignment
from app.services.client_service import ClientService


class PaymentAccessService:
    @staticmethod
    def require_admin(user, permission="payments.manage"):
        account_id, user_id, admin = ClientService.require_permission(user, permission)
        if not admin:
            raise HTTPException(403, "Organization administrator required.")
        return account_id, user_id

    @staticmethod
    def scope_query(query, model, user, permission="payments.view"):
        """For models with account_id, client_id and nullable case_id.
        Transactions and receipts must instead be projected through scoped allocations.
        """
        account_id, user_id, admin = ClientService.require_permission(user, "payments.view")
        ClientService.require_permission(user, permission)
        query = query.filter(model.account_id == account_id)
        if admin:
            return query
        client_access = exists().where(
            ClientAssignment.account_id == model.account_id,
            ClientAssignment.client_id == model.client_id,
            ClientAssignment.user_id == user_id,
        )
        case_access = exists().where(
            CaseAssignment.account_id == model.account_id,
            CaseAssignment.client_id == model.client_id,
            CaseAssignment.case_id == model.case_id,
            CaseAssignment.user_id == user_id,
        )
        return query.filter(or_(client_access, and_(model.case_id.is_not(None), case_access)))

    @classmethod
    def get_visible(cls, db, model, user, record_id, permission="payments.view"):
        record = cls.scope_query(db.query(model), model, user, permission).filter(model.id == record_id).one_or_none()
        if record is None:
            raise HTTPException(404, "Financial record not found.")
        return record
