"""Resolve template content without persisting externally stored payloads."""
import hashlib
import json
from pathlib import Path

from fastapi import HTTPException

from app.services.drive_content_storage import DriveContentStorage


class TemplateContentStorage:
    ROOT = Path(__file__).resolve().parents[1] / "resources" / "legal_templates"
    FIELDS = ("content_html", "original_content_html", "formatted_content_html")

    @classmethod
    def validate(cls, payload):
        if (not isinstance(payload, dict) or payload.get("schema_version") != 1
                or not isinstance(payload.get("content_html"), str)
                or any(payload.get(field) is not None and not isinstance(payload[field], str)
                       for field in cls.FIELDS)):
            raise HTTPException(502, "Invalid template content payload.")
        return {field: payload.get(field) for field in cls.FIELDS}

    @staticmethod
    def encode(payload):
        return json.dumps(payload, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":"), sort_keys=True).encode("utf-8")

    @classmethod
    def repository_content(cls, resource_path, expected_sha256):
        if resource_path.startswith("catalog:"):
            from app.services.legal_template_seed import collect_drafts
            key = resource_path.removeprefix("catalog:")
            draft = next((item for item in collect_drafts() if item["template_key"] == key), None)
            if draft is None:
                raise HTTPException(502, "System template catalog entry unavailable.")
            payload = {"schema_version": 1, "content_html": draft["content_html"],
                       "original_content_html": None, "formatted_content_html": None}
            raw = cls.encode(payload)
            if hashlib.sha256(raw).hexdigest() != expected_sha256:
                raise HTTPException(502, "System template integrity check failed.")
            return cls.validate(payload)
        root = cls.ROOT.resolve()
        path = (root / resource_path).resolve()
        if not path.is_relative_to(root) or path.suffix != ".json":
            raise HTTPException(502, "Invalid system template resource.")
        try:
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != expected_sha256:
                raise HTTPException(502, "System template integrity check failed.")
            return cls.validate(json.loads(raw.decode("utf-8")))
        except (OSError, ValueError) as exc:
            raise HTTPException(502, "System template resource unavailable.") from exc

    @classmethod
    def drive_content(cls, db, owner_id, file_id, expected_sha256):
        return cls.validate(DriveContentStorage.download(
            db, owner_id, file_id, expected_sha256))

    @classmethod
    def upload_custom(cls, db, owner_id, version):
        payload = {"schema_version": 1, **{
            field: getattr(version, field) for field in cls.FIELDS}}
        cls.validate(payload)
        return DriveContentStorage.upload(db, owner_id, version.id, payload)

    @classmethod
    def resolve(cls, db, template, version):
        """Resolve only the storage provider permitted by the template scope."""
        if version.content_expired_at is not None:
            raise HTTPException(410, "Template content has expired.")
        if template.template_scope == "system" and version.repository_content_path and version.canonical_content_sha256:
            return cls.repository_content(
                version.repository_content_path, version.canonical_content_sha256)
        if template.template_scope == "custom" and version.canonical_drive_file_id and version.canonical_content_sha256:
            if not version.storage_owner_user_id or not version.canonical_content_sha256:
                raise HTTPException(502, "Custom template storage metadata is incomplete.")
            try:
                return cls.drive_content(db, version.storage_owner_user_id,
                                         version.canonical_drive_file_id,
                                         version.canonical_content_sha256)
            except HTTPException:
                # During migration a verified fallback is still retained locally.
                if version.content_html and version.fallback_created_at is not None:
                    return cls.validate({"schema_version": 1, **{
                        field: getattr(version, field) for field in cls.FIELDS}})
                raise
        return cls.validate({"schema_version": 1, **{
            field: getattr(version, field) for field in cls.FIELDS}})
