"""Resolve a published primary template without modifying case records."""
from fastapi import HTTPException
from sqlalchemy import select

from app.services.template_content_storage import TemplateContentStorage
from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.repositories.legal_template_repository import LegalTemplateRepository as Repository
from app.services.client_service import ClientService
from app.services.legal_case_template_catalog import resolve_case_template
from app.services.legal_template_placeholders import validate_placeholders


class CaseTemplateSelectionService:
    @classmethod
    def resolve(cls, db, user, data, *, lock=False, allow_pending_analysis=False):
        ClientService.require_permission(user, "cases.create")
        selection = data.template
        if selection is None:
            return None
        entry = resolve_case_template(data.legal_category, data.case_type)
        if entry is None:
            raise HTTPException(422, "Unsupported case type for template creation.")
        query = Repository.visible_query(user)
        if selection.template_id is None:
            query = query.where(
                LegalTemplate.template_scope == "system",
                LegalTemplate.template_kind == "primary",
                LegalTemplate.jurisdiction == entry["jurisdiction"],
                LegalTemplate.legal_category == entry["legal_category"],
                LegalTemplate.case_type == entry["case_type"],
            )
        else:
            query = query.where(LegalTemplate.id == selection.template_id)
        if lock:
            query = query.with_for_update(of=LegalTemplate).execution_options(populate_existing=True)
        template = db.scalar(query)
        if template is None:
            raise HTTPException(404, "Published primary template not found.")
        if (template.template_kind != "primary"
                or template.jurisdiction != entry["jurisdiction"]
                or template.legal_category != entry["legal_category"]
                or template.case_type != entry["case_type"]
                or template.document_type != entry["document_type"]):
            raise HTTPException(422, "Template does not match the selected case type.")
        query = select(LegalTemplateVersion).join(
            LegalTemplate, LegalTemplate.id == LegalTemplateVersion.template_id
        ).where(
            LegalTemplateVersion.template_id == template.id,
            LegalTemplate.status == "published",
            LegalTemplateVersion.language_code == selection.document_language,
            Repository.usable_version_predicate(LegalTemplate.template_scope),
        )
        if selection.version_id is not None:
            query = query.where(LegalTemplateVersion.id == selection.version_id)
        query = query.order_by(LegalTemplateVersion.version_number.desc()).limit(1)
        if lock:
            query = query.with_for_update(of=LegalTemplateVersion).execution_options(populate_existing=True)
        version = db.scalar(query)
        if version is None:
            raise HTTPException(404, "Approved template version not found in the requested language.")
        if not allow_pending_analysis:
            Repository.require_analysis_ready(template, version)
        try:
            validate_placeholders(TemplateContentStorage.resolve(db, template, version)["content_html"], version.field_schema)
        except ValueError as exc:
            raise HTTPException(409, "Selected template requires correction.") from exc
        return {"template": template, "version": version}
