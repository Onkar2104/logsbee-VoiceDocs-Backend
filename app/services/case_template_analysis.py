"""Prepare reusable primary-template fields in a dedicated request transaction."""
import hashlib

from fastapi import HTTPException

from app.models.client import utc_now
from app.services.case_service import CaseService
from app.services.client_service import ClientService
from app.services.case_template_selection import CaseTemplateSelectionService
from app.services.legal_template_analysis import analyze_template
from app.services.legal_template_placeholders import validate_placeholders


class CaseTemplateAnalysis:
    @staticmethod
    def _load(db, user, client_id, data, *, lock=False):
        ClientService.require_permission(user, "cases.create")
        client = ClientService.get_visible(db, user, client_id, "clients.view", lock=lock)
        ClientService.get_visible(db, user, client_id, "cases.create", lock=lock)
        CaseService.require_active(client)
        selected = CaseTemplateSelectionService.resolve(
            db, user, data, lock=lock, allow_pending_analysis=True)
        if selected is None:
            raise HTTPException(422, "Template selection is required.")
        return selected["template"], selected["version"]

    @staticmethod
    def _snapshot(version):
        return (version.language_code, version.original_content_html,
                version.formatted_content_html, version.active_content_variant)

    @staticmethod
    def _cached(version, digest):
        if (version.analysis_status == "completed"
                and version.analysis_content_hash == digest
                and version.analyzed_at is not None):
            validate_placeholders(version.content_html, version.field_schema)
            return True
        return False

    @classmethod
    def prepare(cls, db, user, client_id, data):
        """Own transaction boundaries; never call from atomic case creation."""
        try:
            template, version = cls._load(db, user, client_id, data)
            template_id, version_id = template.id, version.id
            response = {"template_id": template_id, "version_id": version_id}
            if template.template_scope != "custom" or version.activated_at is None:
                db.rollback()
                return response
            snapshot = cls._snapshot(version)
            language, original, formatted, variant = snapshot
            source = formatted if variant == "formatted" else original
            if not source:
                raise HTTPException(409, "Template content is unavailable.")
            digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
            if cls._cached(version, digest):
                db.rollback()
                return response
            pinned = data.model_copy(update={"template": data.template.model_copy(
                update={"template_id": template_id, "version_id": version_id})})
            db.rollback()

            # Only reusable template content and language leave the backend.
            result = analyze_template(source, language)
            if result["analysis_content_hash"] != digest:
                raise ValueError("Analysis hash mismatch.")
            validate_placeholders(result["content_html"], result["field_schema"])

            template, version = cls._load(db, user, client_id, pinned, lock=True)
            if (template.template_scope != "custom" or version.activated_at is None
                    or cls._snapshot(version) != snapshot):
                raise HTTPException(409, "Template changed during preparation.")
            if not cls._cached(version, digest):
                version.content_html = result["content_html"]
                version.field_schema = result["field_schema"]
                version.analysis_content_hash = digest
                version.analyzed_at = utc_now()
                version.analysis_status = "completed"
            db.commit()
            return response
        except (ValueError, KeyError, TypeError) as exc:
            db.rollback()
            raise HTTPException(502, "Template field identification failed.") from exc
        except Exception:
            db.rollback()
            raise
