"""Activate analyzed custom versions without claiming lawyer review."""
import hashlib

from fastapi import HTTPException
from sqlalchemy import select

from app.models.client import utc_now
from app.models.legal_template import LegalTemplateVersion
from app.repositories.legal_template_repository import LegalTemplateRepository as Repository
from app.services.legal_template_placeholders import validate_placeholders


class LegalTemplateActivation:
    @staticmethod
    def activate(db, user, template_id, version_id):
        """Caller owns the transaction; parent lock serializes activation."""
        template = Repository.get_managed(db, user, template_id, lock=True)
        if template.status == "archived":
            raise HTTPException(409, "Archived templates cannot be activated.")
        version = db.scalar(select(LegalTemplateVersion).where(
            LegalTemplateVersion.template_id == template.id,
            LegalTemplateVersion.id == version_id,
        ).with_for_update().execution_options(populate_existing=True))
        if version is None:
            raise HTTPException(404, "Template version not found.")
        if version.activated_at is not None:
            return version
        if (version.review_status != "draft" or version.published_at is not None
                or version.analysis_status != "completed" or version.analyzed_at is None
                or version.original_content_html is None):
            raise HTTPException(409, "Complete workspace analysis before activation.")
        source = (version.formatted_content_html if version.active_content_variant == "formatted"
                  else version.original_content_html)
        if source is None or hashlib.sha256(source.encode("utf-8")).hexdigest() != version.analysis_content_hash:
            raise HTTPException(409, "Template analysis is outdated.")
        try:
            validate_placeholders(version.content_html, version.field_schema)
        except ValueError as exc:
            raise HTTPException(422, "Invalid analyzed template.") from exc
        version.activated_at = utc_now()
        template.status = "published"
        db.flush()
        return version
