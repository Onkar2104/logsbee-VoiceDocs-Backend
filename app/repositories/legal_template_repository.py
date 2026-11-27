"""Account-scoped template queries. Global review is deliberately not exposed."""
from fastapi import HTTPException
from sqlalchemy import and_, or_, select

from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.services.client_service import ClientService


class LegalTemplateRepository:
    @staticmethod
    def approved_version_predicate():
        return and_(LegalTemplateVersion.review_status == "approved",
                    LegalTemplateVersion.reviewed_by.is_not(None),
                    LegalTemplateVersion.reviewed_at.is_not(None),
                    LegalTemplateVersion.published_at.is_not(None))

    @classmethod
    def usable_predicate(cls, account_id):
        approved = select(LegalTemplateVersion.id).where(
            LegalTemplateVersion.template_id == LegalTemplate.id,
            cls.approved_version_predicate(),
        ).correlate(LegalTemplate).exists()
        return and_(LegalTemplate.status == "published", approved,
                    or_(and_(LegalTemplate.template_scope == "system",
                             LegalTemplate.account_id.is_(None)),
                        and_(LegalTemplate.template_scope == "custom",
                             LegalTemplate.account_id == account_id)))

    @classmethod
    def visible_query(cls, user, *, include_managed=False):
        account_id, _, admin = ClientService.require_permission(user, "cases.view")
        predicate = cls.usable_predicate(account_id)
        if include_managed:
            if not admin:
                raise HTTPException(403, "Only account administrators can manage templates.")
            predicate = or_(predicate, and_(LegalTemplate.template_scope == "custom",
                                           LegalTemplate.account_id == account_id))
        return select(LegalTemplate).where(predicate)

    @classmethod
    def get_visible(cls, db, user, template_id, *, include_managed=False):
        row = db.scalar(cls.visible_query(user, include_managed=include_managed).where(
            LegalTemplate.id == template_id))
        if row is None:
            raise HTTPException(404, "Template not found.")
        return row

    @staticmethod
    def require_admin(user):
        account_id, actor_id, admin = ClientService.require_permission(user, "cases.view")
        if not admin:
            raise HTTPException(403, "Only account administrators can manage templates.")
        return account_id, actor_id

    @classmethod
    def get_managed(cls, db, user, template_id, *, lock=False):
        account_id, _ = cls.require_admin(user)
        query = select(LegalTemplate).where(
            LegalTemplate.id == template_id,
            LegalTemplate.template_scope == "custom",
            LegalTemplate.account_id == account_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        row = db.scalar(query)
        if row is None:
            raise HTTPException(404, "Template not found.")
        return row

    @classmethod
    def version_query(cls, db, user, template_id, *, include_managed=False):
        template = cls.get_visible(db, user, template_id, include_managed=include_managed)
        query = select(LegalTemplateVersion).where(
            LegalTemplateVersion.template_id == template.id)
        if not (include_managed and template.template_scope == "custom"):
            query = query.where(cls.approved_version_predicate())
        return query

    @classmethod
    def get_version(cls, db, user, template_id, version_id, *, include_managed=False):
        row = db.scalar(cls.version_query(db, user, template_id,
                        include_managed=include_managed).where(
                            LegalTemplateVersion.id == version_id))
        if row is None:
            raise HTTPException(404, "Template version not found.")
        return row
