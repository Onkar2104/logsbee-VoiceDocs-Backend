from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy.engine import make_url

from app.services import content_cleanup as cleanup


def test_apply_rejects_remote_database(monkeypatch):
    monkeypatch.setattr(cleanup.settings, "environment", "development")
    monkeypatch.setattr(cleanup.settings, "cron_enabled", False)
    monkeypatch.setattr(cleanup.settings, "content_expiration_apply_enabled", False)
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    db = Mock()
    db.get_bind.return_value.url = make_url("postgresql://user@remote.example/db")
    with pytest.raises(RuntimeError, match="loopback"):
        cleanup.ensure_apply_allowed(db, confirmed_database="db", backup_confirmed=True)
    db.scalar.assert_not_called()


def test_apply_requires_backup_confirmation(monkeypatch):
    monkeypatch.setattr(cleanup.settings, "environment", "development")
    monkeypatch.setattr(cleanup.settings, "cron_enabled", False)
    monkeypatch.setattr(cleanup.settings, "content_expiration_apply_enabled", False)
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    with pytest.raises(RuntimeError, match="confirmation"):
        cleanup.ensure_apply_allowed(Mock(), confirmed_database="db", backup_confirmed=False)


def test_apply_rejects_production(monkeypatch):
    monkeypatch.setattr(cleanup.settings, "environment", "production")
    with pytest.raises(RuntimeError, match="local or development"):
        cleanup.ensure_apply_allowed(Mock(), confirmed_database="db", backup_confirmed=True)


def transcript_fixture():
    owner = uuid4()
    row = SimpleNamespace(user_id=owner, is_deleted=False, transcript_expired_at=None,
                          transcript="text", transcript_drive_file_id="remote",
                          transcript_sha256="digest", transcript_fallback_created_at=object())
    db = Mock()
    db.get.return_value = row
    db.scalar.return_value = row
    return db, owner, row


def test_transcript_dry_run_preserves_text(monkeypatch):
    db, owner, row = transcript_fixture()
    monkeypatch.setattr(cleanup.DriveContentStorage, "download",
                        Mock(return_value={"schema_version": 1, "transcript": "text"}))
    assert cleanup.clear_recording_copy(db, uuid4(), owner, transcript=True)
    assert row.transcript == "text"
    db.commit.assert_not_called()


def test_transcript_mismatch_preserves_text(monkeypatch):
    db, owner, row = transcript_fixture()
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    monkeypatch.setattr(cleanup.DriveContentStorage, "download",
                        Mock(return_value={"schema_version": 1, "transcript": "different"}))
    assert not cleanup.clear_recording_copy(db, uuid4(), owner, transcript=True, dry_run=False)
    assert row.transcript == "text"
    db.commit.assert_not_called()


def test_transcript_apply_preserves_remote_references(monkeypatch):
    db, owner, row = transcript_fixture()
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    monkeypatch.setattr(cleanup.DriveContentStorage, "download",
                        Mock(return_value={"schema_version": 1, "transcript": "text"}))
    assert cleanup.clear_recording_copy(db, uuid4(), owner, transcript=True, dry_run=False)
    assert row.transcript is None
    assert row.transcript_fallback_created_at is None
    assert row.transcript_drive_file_id == "remote"
    assert row.transcript_sha256 == "digest"
    db.commit.assert_called_once()


def test_transcript_concurrent_change_is_retained(monkeypatch):
    db, owner, row = transcript_fixture()
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    def download(*args):
        row.transcript = "edited"
        return {"schema_version": 1, "transcript": "text"}
    monkeypatch.setattr(cleanup.DriveContentStorage, "download", download)
    assert not cleanup.clear_recording_copy(db, uuid4(), owner, transcript=True, dry_run=False)
    assert row.transcript == "edited"
    db.commit.assert_not_called()
