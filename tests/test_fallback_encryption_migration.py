from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services.fallback_encryption_migration import migrate, pending_values


def test_pending_values_preserves_empty_and_unicode_content():
    row = SimpleNamespace(
        content="", content_encrypted=None,
        template_values_snapshot="नमस्कार", template_values_snapshot_encrypted=None,
    )
    assert pending_values(row, ("content", "template_values_snapshot")) == {
        "content": "", "template_values_snapshot": "नमस्कार",
    }


def test_pending_values_skips_existing_ciphertext_and_null():
    row = SimpleNamespace(
        content="", content_encrypted="existing-envelope",
        template_values_snapshot=None, template_values_snapshot_encrypted=None,
    )
    assert pending_values(row, ("content", "template_values_snapshot")) == {}


@pytest.mark.parametrize("size", [0, 101])
def test_invalid_batch_size_rejected_before_database_access(size):
    db = Mock()
    with pytest.raises(ValueError):
        migrate(db, batch_size=size)
    assert not db.mock_calls


def test_disabled_encryption_blocks_apply(monkeypatch):
    from app.services import fallback_encryption_migration as migration
    monkeypatch.setattr(migration.settings, "fallback_content_encryption_enabled", False)
    db = Mock()
    with pytest.raises(RuntimeError):
        migrate(db, apply=True)
    assert not db.mock_calls
