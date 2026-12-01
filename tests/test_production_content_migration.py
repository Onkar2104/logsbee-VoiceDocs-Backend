from unittest.mock import MagicMock

import pytest
from sqlalchemy.engine import make_url

from app.services import production_content_migration as migration


@pytest.fixture
def target(monkeypatch):
    monkeypatch.setattr(migration.settings, "environment", "production")
    for flag in ("cron_enabled", "verified_content_cleanup_enabled",
                 "content_expiration_apply_enabled", "trash_cleanup_apply_enabled"):
        monkeypatch.setattr(migration.settings, flag, False)
    db = MagicMock()
    db.get_bind.return_value.url = make_url("postgresql+psycopg://user@prod.example/db")
    db.execute.return_value.one.return_value = ("db", "public")
    db.execute.return_value.scalars.return_value.all.return_value = [migration.TARGET_REVISION]
    return db


def verify(db, **kwargs):
    options = dict(host="prod.example", database="db", apply=True,
                   backup_confirmed=True, maintenance_confirmed=True)
    options.update(kwargs)
    migration.verify_target(db, **options)


def test_confirmed_target(target):
    verify(target)
    target.rollback.assert_called_once()
    target.commit.assert_not_called()


@pytest.mark.parametrize("flag", ["backup_confirmed", "maintenance_confirmed"])
def test_requires_confirmations(target, flag):
    with pytest.raises(RuntimeError, match="confirmation"):
        verify(target, **{flag: False})
    target.execute.assert_not_called()


@pytest.mark.parametrize("flag", ["cron_enabled", "verified_content_cleanup_enabled",
                                   "content_expiration_apply_enabled", "trash_cleanup_apply_enabled"])
def test_rejects_enabled_cleanup(target, monkeypatch, flag):
    monkeypatch.setattr(migration.settings, flag, True)
    with pytest.raises(RuntimeError, match="Disable CRON"):
        verify(target)
    target.execute.assert_not_called()


@pytest.mark.parametrize("options", [{"host": "wrong.example"}, {"database": "wrong"}])
def test_rejects_wrong_target(target, options):
    with pytest.raises(RuntimeError, match="connection"):
        verify(target, **options)


def test_rejects_wrong_revision(target):
    target.execute.return_value.scalars.return_value.all.return_value = ["0032_template_activation"]
    with pytest.raises(RuntimeError, match="Alembic"):
        verify(target)


def test_dry_run_without_confirmations(target):
    verify(target, apply=False, backup_confirmed=False, maintenance_confirmed=False)
    target.commit.assert_not_called()


def test_rejects_nonproduction(target, monkeypatch):
    monkeypatch.setattr(migration.settings, "environment", "local")
    with pytest.raises(RuntimeError, match="production environment"):
        verify(target)
