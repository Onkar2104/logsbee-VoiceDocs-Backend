"""Clear only template HTML whose external copy has been independently verified."""
import logging

from sqlalchemy import and_, or_, select
from app.core.config import settings
from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.services.template_content_storage import TemplateContentStorage

log = logging.getLogger(__name__)
FIELDS = TemplateContentStorage.FIELDS


def eligible(template, version):
    if (version.content_expired_at is not None or version.fallback_created_at is None
            or not version.canonical_content_sha256):
        return False
    if template.template_scope == "system":
        return bool(version.repository_content_path)
    if template.template_scope != "custom":
        return False
    # Pending analysis may still modify content. Keep its fallback until completed.
    immutable = (version.published_at is not None or
                 (version.activated_at is not None and version.analysis_status == "completed"))
    return bool(immutable and version.storage_owner_user_id and version.canonical_drive_file_id)


def state(template, version):
    return (template.id, template.template_scope, template.created_by,
            version.template_id, version.storage_owner_user_id,
            version.repository_content_path, version.canonical_drive_file_id,
            version.canonical_content_sha256, version.fallback_created_at,
            version.activated_at, version.published_at, version.analysis_status,
            version.active_content_variant, version.analysis_content_hash,
            version.review_status, version.content_expired_at,
            {field: getattr(version, field) for field in FIELDS})


def clear_verified_template(db, version_id, *, dry_run=True):
    if not dry_run and not settings.verified_content_cleanup_enabled:
        raise RuntimeError("Verified content cleanup disabled.")
    version = db.get(LegalTemplateVersion, version_id)
    if version is None:
        return False
    template = db.get(LegalTemplate, version.template_id)
    if template is None or not eligible(template, version):
        return False
    before = state(template, version)
    template_id = template.id
    snapshot = before[-1]
    if template.template_scope == "system":
        external = TemplateContentStorage.repository_content(
            version.repository_content_path, version.canonical_content_sha256)
    else:
        external = TemplateContentStorage.drive_content(
            db, version.storage_owner_user_id, version.canonical_drive_file_id,
            version.canonical_content_sha256)
    if external != snapshot:
        db.rollback()
        return False
    # Lock parent first, matching the template management lock order.
    template = db.scalar(select(LegalTemplate).where(LegalTemplate.id == template_id)
                         .with_for_update().execution_options(populate_existing=True))
    current = db.scalar(select(LegalTemplateVersion).where(LegalTemplateVersion.id == version_id)
                        .with_for_update().execution_options(populate_existing=True))
    if (template is None or current is None or not eligible(template, current)
            or state(template, current) != before):
        db.rollback()
        return False
    if dry_run:
        db.rollback()
        return True
    # Empty markers preserve the null/non-null shape of activation constraints.
    current.content_html = ""
    if current.original_content_html is not None:
        current.original_content_html = ""
    if current.formatted_content_html is not None:
        current.formatted_content_html = ""
    current.fallback_created_at = None
    db.commit()
    return True


def run_template_cleanup(db, *, dry_run=True, limit=25):
    if not dry_run and not settings.verified_content_cleanup_enabled:
        raise RuntimeError("Verified content cleanup disabled.")
    version = LegalTemplateVersion
    template = LegalTemplate
    result = {"dry_run": dry_run, "verified": 0, "failed": 0}
    for scope in ("system", "custom"):
        query = select(version.id).join(template, template.id == version.template_id).where(
            template.template_scope == scope, version.content_expired_at.is_(None),
            version.fallback_created_at.is_not(None), version.canonical_content_sha256.is_not(None))
        if scope == "system":
            query = query.where(version.repository_content_path.is_not(None))
        else:
            query = query.where(version.storage_owner_user_id.is_not(None),
                                version.canonical_drive_file_id.is_not(None),
                                or_(version.published_at.is_not(None),
                                    and_(version.activated_at.is_not(None),
                                         version.analysis_status == "completed")))
        ids = db.scalars(query.order_by(version.fallback_created_at, version.id).limit(limit)).all()
        for version_id in ids:
            try:
                if clear_verified_template(db, version_id, dry_run=dry_run):
                    result["verified"] += 1
                else:
                    db.rollback()
                    result["failed"] += 1
            except Exception as exc:
                db.rollback()
                result["failed"] += 1
                log.warning("Template cleanup skipped: scope=%s error=%s", scope, type(exc).__name__)
    return result
