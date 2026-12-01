from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models.document import Document
from app.services import verified_content_cleanup as cleanup


@pytest.fixture
def resource(monkeypatch):
    owner = uuid4()
    row = SimpleNamespace(
        id=uuid4(), owner_user_id=owner, is_deleted=False,
        content_expired_at=None, fallback_created_at=datetime.now(timezone.utc),
        canonical_drive_file_id="remote-file", canonical_content_sha256="digest",
        backup_status="backed_up", content="<p>Original text</p>", template_values_snapshot=None,
    )
    db = MagicMock()
    db.get.return_value = row
    db.scalar.return_value = row
    download = MagicMock(return_value={"schema_version": 1, "content": row.content})
    monkeypatch.setattr(cleanup.DriveContentStorage, "download", download)
    return db, row, owner, download


def test_cleanup_disabled_by_default(resource, monkeypatch):
    db, row, owner, download = resource
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", False)
    with pytest.raises(RuntimeError):
        cleanup.clear_verified(db, Document, row.id, owner, dry_run=False)
    download.assert_not_called()
    db.commit.assert_not_called()


def test_dry_run_preserves_content(resource):
    db, row, owner, download = resource
    assert cleanup.clear_verified(db, Document, row.id, owner)
    assert row.content == "<p>Original text</p>"
    assert row.fallback_created_at is not None
    db.commit.assert_not_called()


def test_matching_backup_can_clear_content(resource, monkeypatch):
    db, row, owner, download = resource
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    assert cleanup.clear_verified(db, Document, row.id, owner, dry_run=False)
    assert row.content == ""
    assert row.fallback_created_at is None
    assert row.canonical_drive_file_id == "remote-file"
    db.commit.assert_called_once()


def test_mismatched_remote_preserves_content(resource, monkeypatch):
    db, row, owner, download = resource
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    download.return_value = {"schema_version": 1, "content": "Wrong"}
    assert not cleanup.clear_verified(db, Document, row.id, owner, dry_run=False)
    assert row.content == "<p>Original text</p>"
    db.commit.assert_not_called()


def test_concurrent_edit_preserves_content(resource, monkeypatch):
    db, row, owner, download = resource
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    def changed(*args):
        row.content = "New edit"
        return {"schema_version": 1, "content": "<p>Original text</p>"}
    download.side_effect = changed
    assert not cleanup.clear_verified(db, Document, row.id, owner, dry_run=False)
    assert row.content == "New edit"
    db.commit.assert_not_called()


def test_wrong_owner_rejected(resource):
    db, row, owner, download = resource
    assert not cleanup.clear_verified(db, Document, row.id, uuid4())
    download.assert_not_called()


def test_expired_content_rejected(resource):
    db, row, owner, download = resource
    row.content_expired_at = datetime.now(timezone.utc)
    assert not cleanup.clear_verified(db, Document, row.id, owner)
    download.assert_not_called()


def test_case_snapshot_requires_complete_backup(resource, monkeypatch):
    db, row, owner, download = resource
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    row.template_values_snapshot = '{"client.name":"Example"}'
    assert not cleanup.clear_verified(db, Document, row.id, owner, dry_run=False)
    assert row.template_values_snapshot == '{"client.name":"Example"}'
    assert row.content == "<p>Original text</p>"
    db.commit.assert_not_called()


def test_case_snapshot_verified_and_cleared_together(resource, monkeypatch):
    db, row, owner, download = resource
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    row.template_values_snapshot = '{"client.name":"Example"}'
    download.return_value = {"schema_version": 1, "content": row.content,
                             "template_values_snapshot": row.template_values_snapshot}
    assert cleanup.clear_verified(db, Document, row.id, owner, dry_run=False)
    assert row.content == ""
    assert row.template_values_snapshot is None
    assert row.fallback_created_at is None
    db.commit.assert_called_once()


def test_concurrent_snapshot_change_prevents_cleanup(resource, monkeypatch):
    db, row, owner, download = resource
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    row.template_values_snapshot = '{"client.name":"Old"}'
    def changed(*args):
        row.template_values_snapshot = '{"client.name":"New"}'
        return {"schema_version": 1, "content": row.content,
                "template_values_snapshot": '{"client.name":"Old"}'}
    download.side_effect = changed
    assert not cleanup.clear_verified(db, Document, row.id, owner, dry_run=False)
    assert row.template_values_snapshot == '{"client.name":"New"}'
    db.commit.assert_not_called()
