"""Custom template management. The caller owns the transaction."""
from uuid import uuid4

from fastapi import HTTPException

from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.repositories.legal_template_repository import LegalTemplateRepository as Repository
from app.schemas.legal_template import TemplateCreate, TemplateUpdate
from app.services.legal_case_template_catalog import resolve_case_template
from app.services.legal_supporting_template_drafts import SUPPORTING_TYPES
from app.services.legal_template_placeholders import validate_placeholders


class LegalTemplateManagement:
    @classmethod
    def create_custom(cls, db, user, data: TemplateCreate):
        account_id, actor_id = Repository.require_admin(user)
        entry = resolve_case_template(data.legal_category, data.case_type)
        if entry is None or entry["case_type"] != data.case_type:
            raise HTTPException(422, "Unsupported legal category or case type.")
        if data.template_kind == "primary":
            if data.document_type != entry["document_type"]:
                raise HTTPException(422, "Primary document type must match the case type.")
        elif data.document_type not in SUPPORTING_TYPES or data.document_type == entry["document_type"]:
            raise HTTPException(422, "Unsupported supporting document type.")
        field_schema = data.version.field_schema.model_dump(mode="json")
        try:
            validate_placeholders(data.version.content_html, field_schema)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        template_id = uuid4()
        template = LegalTemplate(
            id=template_id, account_id=account_id, created_by=actor_id,
            template_key=f"custom:{template_id}", template_scope="custom",
            name=data.name, template_kind=data.template_kind,
            jurisdiction=entry["jurisdiction"], legal_category=entry["legal_category"],
            case_type=entry["case_type"], document_type=data.document_type,
            status="draft",
        )
        db.add(template)
        db.flush()
        version = LegalTemplateVersion(
            id=uuid4(), template_id=template.id, version_number=1,
            language_code=data.version.language_code,
            content_html=data.version.content_html, field_schema=field_schema,
            review_status="draft", storage_owner_user_id=actor_id,
        )
        db.add(version)
        db.flush()
        return {"template": template, "version": version}


    @classmethod
    def update_custom(cls, db, user, template_id, data: TemplateUpdate):
        template = Repository.get_managed(db, user, template_id, lock=True)
        if template.status == "archived":
            raise HTTPException(409, "Archived templates cannot be edited.")
        template.name = data.name
        db.flush()
        return template

    @classmethod
    def archive_custom(cls, db, user, template_id):
        """Idempotent soft deletion; retain versions and document references."""
        template = Repository.get_managed(db, user, template_id, lock=True)
        if template.status != "archived":
            template.status = "archived"
            db.flush()
        return template
