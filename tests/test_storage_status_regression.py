from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.services.content_storage_status import storage_fields


@pytest.mark.parametrize("references", [
    {"canonical_content_sha256": "digest"},
    {"canonical_drive_file_id": "remote"},
    {"drive_file_id": "legacy"},
    {"backup_status": "backed_up"},
])
def test_partial_backup_has_no_expiration_deadline(references):
    row = SimpleNamespace(fallback_created_at=datetime.now(timezone.utc), **references)
    result = storage_fields(row)
    assert result["storage_status"] == "legacy"
    assert result["retention_expires_at"] is None


def test_unbacked_content_has_retention_deadline():
    started = datetime.now(timezone.utc)
    result = storage_fields(SimpleNamespace(fallback_created_at=started))
    assert result["storage_status"] == "pending"
    assert result["retention_expires_at"] == started + timedelta(days=15)


def test_complete_backup_has_no_retention_deadline():
    row = SimpleNamespace(fallback_created_at=datetime.now(timezone.utc),
                          canonical_drive_file_id="remote", canonical_content_sha256="digest")
    result = storage_fields(row)
    assert result["storage_status"] == "verified"
    assert result["retention_expires_at"] is None
