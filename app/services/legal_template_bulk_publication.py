"""Export system drafts for legal review, then validate or publish an explicit reviewed selection.

The reviewer authenticates against the configured Logsbee identity service.
No template is approved merely by exporting it or running a dry-run.
"""
import argparse
import getpass
import hashlib
import json
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from app.core.config import settings
from app.integrations.logsbee.client import logsbee_client
from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.schemas.legal_template import TemplateReviewRequest
from app.services.legal_template_placeholders import validate_placeholders
from app.services.legal_template_publication import LegalTemplatePublication as Publication
from app.services.template_content_storage import TemplateContentStorage


def fingerprint(template, version, content):
    payload = {
        "template_id": str(template.id), "version_id": str(version.id),
        "template_key": template.template_key, "name": template.name,
        "template_kind": template.template_kind, "jurisdiction": template.jurisdiction,
        "legal_category": template.legal_category, "case_type": template.case_type,
        "document_type": template.document_type, "language_code": version.language_code,
        "version_number": version.version_number, "content": content,
        "field_schema": version.field_schema,
    }
    return hashlib.sha256(TemplateContentStorage.encode(payload)).hexdigest()


def reviewed_selection(manifest, kind=None):
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise ValueError("Invalid review manifest.")
    items = manifest.get("templates")
    if not isinstance(items, list):
        raise ValueError("Invalid template list.")
    selected = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Invalid review entry.")
        if item.get("reviewed") is not True:
            continue
        if kind and item.get("template_kind") != kind:
            continue
        tid, vid = UUID(item["template_id"]), UUID(item["version_id"])
        digest = item["fingerprint"]
        notes = item.get("review_notes", "")
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("Invalid review fingerprint.")
        if not isinstance(notes, str) or not notes.strip() or len(notes) > 10000:
            raise ValueError("Each selected template requires actual review notes.")
        if (tid, vid) in seen:
            raise ValueError("Duplicate reviewed template version.")
        seen.add((tid, vid))
        selected.append((tid, vid, digest, notes.strip(), item.get("template_kind")))
    if not selected:
        raise ValueError("No explicitly reviewed templates selected.")
    return sorted(selected, key=lambda item: (item[0], item[1]))


def snapshot(db, template, version):
    if not version.repository_content_path or not version.canonical_content_sha256:
        raise ValueError("System template repository link or checksum missing.")
    content = TemplateContentStorage.repository_content(
        version.repository_content_path, version.canonical_content_sha256)
    if content != TemplateContentStorage.resolve(db, template, version):
        raise ValueError("Database and repository template content differ.")
    validate_placeholders(content["content_html"], version.field_schema)
    return content


def export_manifest(db, user, kind=None):
    Publication.require_reviewer(user)
    query = select(LegalTemplate, LegalTemplateVersion).join(
        LegalTemplateVersion, LegalTemplateVersion.template_id == LegalTemplate.id
    ).where(LegalTemplate.template_scope == "system", LegalTemplate.account_id.is_(None),
            LegalTemplate.status != "archived", LegalTemplateVersion.content_expired_at.is_(None),
            LegalTemplateVersion.published_at.is_(None))
    if kind:
        query = query.where(LegalTemplate.template_kind == kind)
    entries = []
    for template, version in db.execute(query.order_by(LegalTemplate.template_key, LegalTemplateVersion.id)):
        content = snapshot(db, template, version)
        entries.append({
            "template_id": str(template.id), "version_id": str(version.id),
            "template_key": template.template_key, "name": template.name,
            "template_kind": template.template_kind, "legal_category": template.legal_category,
            "case_type": template.case_type, "language_code": version.language_code,
            "version_number": version.version_number, "review_status": version.review_status,
            "content_html": content["content_html"], "field_schema": version.field_schema,
            "fingerprint": fingerprint(template, version, content),
            "reviewed": False, "review_notes": "",
        })
    return {"schema_version": 1, "templates": entries}


def process(db, user, manifest, *, apply=False, kind=None, progress=None):
    _, actor_id = Publication.require_reviewer(user)
    selected = reviewed_selection(manifest, kind)
    report = {"selected": len(selected), "ready": 0, "published": 0, "already_published": 0}
    total = len(selected)
    if progress:
        progress(f"{'Publication' if apply else 'Dry-run'}: {total} templates selected.")

    def completed(index, status):
        if progress:
            progress(f"{index}/{total} templates processed ({index / total:.1%}) | {status}")

    for index, (tid, vid, digest, notes, expected_kind) in enumerate(selected, start=1):
        template, version, _ = Publication._locked(db, user, tid, vid, system=True)
        content = snapshot(db, template, version)
        if template.template_kind != expected_kind or fingerprint(template, version, content) != digest:
            raise ValueError(f"Reviewed content changed for template {tid}; export and review again.")
        if version.published_at is not None:
            if version.review_status != "approved" or template.status != "published":
                raise ValueError("Inconsistent publication state.")
            report["already_published"] += 1
            completed(index, "already published")
            continue
        if version.review_status not in ("draft", "pending_review", "approved"):
            raise ValueError("Unexpected review state.")
        if version.review_status == "approved" and (not version.reviewed_by or not version.reviewed_at):
            raise ValueError("Approved version lacks review evidence.")
        report["ready"] += 1
        if not apply:
            completed(index, "validated")
            continue
        if version.review_status == "draft":
            Publication.submit(db, user, tid, vid, system=True)
        if version.review_status == "pending_review":
            Publication.review(db, user, tid, vid,
                               TemplateReviewRequest(approved=True, notes=notes), system=True)
        Publication.publish(db, user, tid, vid, system=True)
        report["published"] += 1
        completed(index, "staged for publication (not committed)")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--export", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--kind", choices=("primary", "supporting"))
    parser.add_argument("--confirm-reviewed", action="store_true")
    parser.add_argument("--allow-production", action="store_true")
    parser.add_argument("--quiet", action="store_true", help="Suppress live progress; keep JSON report.")
    args = parser.parse_args()
    if args.apply and not args.confirm_reviewed:
        parser.error("Apply requires --confirm-reviewed after actual legal review.")
    if args.apply and settings.environment.strip().lower() in ("prod", "production") and not args.allow_production:
        parser.error("Production apply requires --allow-production.")
    if args.export and args.manifest.exists():
        parser.error("Manifest already exists; choose a new file to avoid losing review notes.")
    token = getpass.getpass("Authorized reviewer's access token: ").strip()
    if not token:
        parser.error("Access token required.")
    user = logsbee_client.get_current_user(token)
    progress = None if args.quiet else lambda message: print(message, file=sys.stderr, flush=True)
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        try:
            if args.export:
                report = export_manifest(db, user, args.kind)
                db.rollback()
                with args.manifest.open("x", encoding="utf-8") as output:
                    json.dump(report, output, ensure_ascii=False, indent=2)
                result = {"exported": len(report["templates"])}
            else:
                manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
                result = process(db, user, manifest, apply=args.apply, kind=args.kind, progress=progress)
                if args.apply:
                    if progress:
                        progress("All selected templates processed. Committing transaction...")
                    db.commit()
                    if progress:
                        progress("Publication transaction committed.")
                else:
                    db.rollback()
                    if progress:
                        progress("Dry-run complete. No changes committed.")
        except (Exception, KeyboardInterrupt):
            db.rollback()
            if progress and args.apply:
                progress("Publication interrupted or failed. Verify publication status before retrying.")
            raise
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
