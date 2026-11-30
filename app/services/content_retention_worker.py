"""Read-only retention inventory pending destructive cleanup rollout."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func, or_
from app.core.config import settings
from app.models.document import Document
from app.models.document_format_version import DocumentFormatVersion
from app.models.google_drive import AudioRecording
from app.models.legal_template import LegalTemplate, LegalTemplateVersion


def retention_inventory(db, *, now=None):
    now = now or datetime.now(timezone.utc)
    days = settings.content_retention_days
    if days != 15:
        raise ValueError("Content retention must be 15 days.")
    categories = {
        "documents": select(Document).where(Document.is_deleted.is_(False),
            Document.canonical_content_sha256.is_(None), Document.content_expired_at.is_(None)),
        "versions": select(DocumentFormatVersion).join(Document,
            Document.id == DocumentFormatVersion.document_id).where(
            Document.is_deleted.is_(False), DocumentFormatVersion.is_deleted.is_(False),
            DocumentFormatVersion.canonical_content_sha256.is_(None),
            DocumentFormatVersion.content_expired_at.is_(None)),
        "custom_templates": select(LegalTemplateVersion).join(LegalTemplate).where(
            LegalTemplate.template_scope == "custom", LegalTemplateVersion.canonical_content_sha256.is_(None),
            LegalTemplateVersion.content_expired_at.is_(None)),
        "audio": select(AudioRecording).where(AudioRecording.is_deleted.is_(False),
            AudioRecording.file_data.is_not(None), AudioRecording.content_expired_at.is_(None)),
    }
    result = {}
    for name, query in categories.items():
        pending = query.subquery()
        age = pending.c.fallback_created_at
        result[name] = {}
        for label, minimum, maximum in (("day_7_to_11", 7, 12), ("day_12_to_13", 12, 14),
                                       ("day_14", 14, 15), ("expired", 15, None)):
            count = select(func.count()).select_from(pending).where(age <= now - timedelta(days=minimum))
            if maximum is not None:
                count = count.where(age > now - timedelta(days=maximum))
            result[name][label] = db.scalar(count)
    return {"dry_run": True, "retention_days": days, "categories": result}


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", required=True)
    parser.parse_args()
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        print(json.dumps(retention_inventory(db)))
