"""Link matching existing system versions to repository catalog content.

No content is cleared. Modified or translated versions require separate export.
"""
import argparse
import hashlib
from sqlalchemy import select
from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.resources.legal_templates.v1.legal_template_drafts import get_primary_drafts
from app.resources.legal_templates.v1.legal_supporting_template_drafts import get_supporting_drafts
from app.services.template_content_storage import TemplateContentStorage


def link_system_templates(db, *, apply=False):
    drafts = {item["template_key"]: item for item in get_primary_drafts() + get_supporting_drafts()}
    counts = {"matched": 0, "unmatched": 0, "linked": 0}
    rows = db.execute(select(LegalTemplate, LegalTemplateVersion).join(
        LegalTemplateVersion, LegalTemplateVersion.template_id == LegalTemplate.id
    ).where(LegalTemplate.template_scope == "system")).all()
    for template, version in rows:
        draft = drafts.get(template.template_key)
        if (not draft or version.language_code != "en" or version.version_number != 1
                or version.content_html != draft["content_html"]
                or version.field_schema != draft["field_schema"]
                or version.original_content_html is not None
                or version.formatted_content_html is not None):
            counts["unmatched"] += 1
            continue
        payload = {"schema_version": 1, "content_html": draft["content_html"],
                   "original_content_html": None, "formatted_content_html": None}
        digest = hashlib.sha256(TemplateContentStorage.encode(payload)).hexdigest()
        counts["matched"] += 1
        if apply:
            version.repository_content_path = "catalog-v1:" + template.template_key
            version.canonical_content_sha256 = digest
            counts["linked"] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        result = link_system_templates(db, apply=args.apply)
        if args.apply:
            db.commit()
        else:
            db.rollback()
    print(result)


if __name__ == "__main__":
    main()
