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
        if resource_path.startswith(("catalog:", "catalog-v1:")):
            from app.resources.legal_templates.v1.legal_template_drafts import get_primary_drafts
            from app.resources.legal_templates.v1.legal_supporting_template_drafts import get_supporting_drafts
            key = resource_path.split(":", 1)[1]
            draft = next((item for item in get_primary_drafts() + get_supporting_drafts() if item["template_key"] == key), None)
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
    def local_payload(cls, version):
        from app.core.config import settings
        from app.services.fallback_payload_codec import read_field
        return {field: read_field(
            settings, "legal_template_versions", version.id, field,
            plaintext=getattr(version, field, None),
            envelope=getattr(version, field + "_encrypted", None),
        ) if getattr(version, field + "_encrypted", None) is not None
            else getattr(version, field, None) for field in cls.FIELDS}

    @classmethod
    def protect_write(cls, template, version, values):
        """Persist explicit content updates without exposing plaintext on flush."""
        from app.core.config import settings
        from app.services.fallback_row_storage import write_payload
        if template.template_scope != "custom":
            for field, value in values.items():
                setattr(version, field, value)
            return
        if settings.fallback_content_encryption_enabled or any(
            getattr(version, field + "_encrypted", None) is not None for field in values
        ):
            write_payload(settings, version, "legal_template_versions", values)
        else:
            for field, value in values.items():
                setattr(version, field, value)

    @classmethod
    def upload_custom(cls, db, owner_id, version):
        payload = {"schema_version": 1, **cls.local_payload(version)}
        cls.validate(payload)
        return DriveContentStorage.upload(db, owner_id, version.id, payload)

    @classmethod
    def resolve(cls, db, template, version):
        """Prefer retained local content, otherwise read the verified external copy."""
        if getattr(version, "content_expired_at", None) is not None:
            raise HTTPException(410, "Template content has expired.")
        if getattr(version, "fallback_created_at", None) is None:
            digest = getattr(version, "canonical_content_sha256", None)
            path = getattr(version, "repository_content_path", None)
            file_id = getattr(version, "canonical_drive_file_id", None)
            if template.template_scope == "system" and path and digest:
                return cls.repository_content(path, digest)
            if template.template_scope == "custom" and file_id and digest:
                owner = getattr(version, "storage_owner_user_id", None)
                if not owner:
                    raise HTTPException(502, "Custom template storage metadata is incomplete.")
                return cls.drive_content(db, owner, file_id, digest)
        return cls.validate({"schema_version": 1, **cls.local_payload(version)})

    @classmethod
    def hydrate(cls, db, template, version):
        """Materialize a cleared version for read-only consumers without ORM writes."""
        if getattr(version, "content_expired_at", None) is not None:
            raise HTTPException(410, "Template content has expired.")
        if ((getattr(version, "fallback_created_at", None) is None
                and getattr(version, "canonical_content_sha256", None))
                or any(getattr(version, field + "_encrypted", None) is not None for field in cls.FIELDS)):
            from sqlalchemy.orm.attributes import set_committed_value
            for field, value in cls.resolve(db, template, version).items():
                set_committed_value(version, field, value)
        return version

    @classmethod
    def reopen_for_write(cls, db, template, version):
        """Recreate a complete fallback before changing an externally stored version.

        Caller must hold the template and version row locks and commit the edit
        before attempting the next Drive upload.
        """
        from app.models.client import utc_now
        from sqlalchemy.orm.attributes import flag_modified

        payload = cls.resolve(db, template, version)
        was_external = version.fallback_created_at is None
        from app.core.config import settings

        if template.template_scope == "custom" and (
            settings.fallback_content_encryption_enabled or any(
                getattr(version, field + "_encrypted", None) is not None
                for field in cls.FIELDS
            )
        ):
            # Protect the entire payload, including unchanged source fields.
            cls.protect_write(template, version, payload)
        else:
            for field, value in payload.items():
                setattr(version, field, value)
                if was_external:
                    # Hydrated values may already be in ORM committed state.
                    flag_modified(version, field)
        if was_external:
            version.fallback_created_at = utc_now()
        version.canonical_content_sha256 = None
        return version
