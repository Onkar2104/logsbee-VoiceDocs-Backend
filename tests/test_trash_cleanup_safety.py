"""Scheduled Trash cleanup must require explicit authorization before mutation."""
from datetime import datetime, timezone
from unittest.mock import MagicMock, Mock

import pytest

from app.core.config import settings
from app.services.document_service import DocumentService, GoogleDriveService

FLAGS = ("cron_enabled", "cron_trash_cleanup_enabled", "trash_cleanup_apply_enabled")


@pytest.mark.parametrize("disabled", FLAGS)
def test_each_trash_apply_switch_is_required(monkeypatch, disabled):
    for flag in FLAGS:
        monkeypatch.setattr(settings, flag, flag != disabled)
    db = MagicMock()
    remote = Mock(side_effect=AssertionError("Drive must not be contacted"))
    monkeypatch.setattr(GoogleDriveService, "delete_drive_file", remote)
    with pytest.raises(RuntimeError, match="Permanent scheduled Trash cleanup is disabled"):
        DocumentService.purge_expired_trash(db, dry_run=False)
    db.query.assert_not_called()
    db.delete.assert_not_called()
    db.commit.assert_not_called()
    remote.assert_not_called()


def test_default_dry_run_even_with_all_apply_flags_enabled(monkeypatch):
    for flag in FLAGS:
        monkeypatch.setattr(settings, flag, True)
    db = MagicMock()
    db.query.return_value.filter.return_value.count.return_value = 0
    db.query.return_value.join.return_value.filter.return_value.count.return_value = 0
    db.query.return_value.filter.return_value.filter.return_value.count.return_value = 0
    remote = Mock(side_effect=AssertionError("Drive must not be contacted"))
    monkeypatch.setattr(GoogleDriveService, "delete_drive_file", remote)
    result = DocumentService.purge_expired_trash(db, now=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert result["dry_run"] is True
    assert result["retention_days"] == 30
    assert all(value == 0 for value in result["candidates"].values())
    db.delete.assert_not_called()
    db.flush.assert_not_called()
    db.commit.assert_not_called()
    remote.assert_not_called()
