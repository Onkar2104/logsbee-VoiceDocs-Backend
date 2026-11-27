"""Explicit, insert-only seeding of unreviewed system template drafts."""
import argparse
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.models.client import utc_now
from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.services.legal_template_drafts import get_primary_drafts
from app.services.legal_supporting_template_drafts import get_supporting_drafts
from app.services.legal_template_languages import validate_translation


def collect_drafts():
    drafts = get_primary_drafts() + get_supporting_drafts()
    keys = set()
    for draft in drafts:
        key = draft["template_key"]
        if key in keys or len(key) > 150:
            raise ValueError("Duplicate or oversized system template key")
        keys.add(key)
        validate_translation(draft["content_html"], draft["content_html"],
                             draft["field_schema"], draft["field_schema"])
    return drafts


def seed_system_templates(db, drafts=None):
    """Caller owns transaction. Never update existing templates or versions."""
    if drafts is None:
        drafts = collect_drafts()
    counts = {"templates_created": 0, "versions_created": 0, "templates_existing": 0}
    for draft in sorted(drafts, key=lambda item: item["template_key"]):
        now = utc_now()
        values = {key: draft[key] for key in (
            "name", "template_key", "template_kind", "jurisdiction",
            "legal_category", "case_type", "document_type"
        )}
        statement = insert(LegalTemplate).values(
            **values, id=uuid.uuid4(), account_id=None, template_scope="system",
            status="draft", created_at=now, updated_at=now,
        ).on_conflict_do_nothing(
            index_elements=[LegalTemplate.template_key],
            index_where=LegalTemplate.template_scope == "system",
        ).returning(LegalTemplate.id)
        template_id = db.execute(statement).scalar_one_or_none()
        if template_id is None:
            existing = db.execute(select(LegalTemplate).where(
                LegalTemplate.template_scope == "system",
                LegalTemplate.template_key == draft["template_key"],
            ).with_for_update()).scalar_one()
            for key in ("template_kind", "jurisdiction", "legal_category", "case_type", "document_type"):
                if getattr(existing, key) != draft[key]:
                    raise ValueError("Existing system template identity mismatch")
            counts["templates_existing"] += 1
            # Existing templates, including archived ones, are entirely untouched.
            continue
        counts["templates_created"] += 1
        db.execute(insert(LegalTemplateVersion).values(
            id=uuid.uuid4(), template_id=template_id, version_number=1,
            language_code="en", content_html=draft["content_html"],
            field_schema=draft["field_schema"], review_status="draft",
            created_at=now,
        ))
        counts["versions_created"] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    drafts = collect_drafts()
    if args.dry_run:
        print({"primary": sum(d["template_kind"] == "primary" for d in drafts),
               "supporting": sum(d["template_kind"] == "supporting" for d in drafts),
               "total": len(drafts), "database_writes": 0})
        return
    from app.db.session import SessionLocal
    with SessionLocal.begin() as db:
        counts = seed_system_templates(db, drafts)
    print(counts)


if __name__ == "__main__":
    main()
