import sys
from unittest.mock import MagicMock

import pytest

from app.services import content_storage_migration as migration


@pytest.mark.parametrize(
    "environment, mode, permission, allowed",
    [
        ("production", "--apply", None, False),
        ("prod", "--apply", "false", False),
        ("production", "--apply", "1", False),
        ("production", "--apply", "true", True),
        ("production", "--dry-run", None, True),
        ("development", "--apply", None, True),
    ],
)
def test_cli_production_permission(monkeypatch, environment, mode, permission, allowed):
    from app.db import session

    monkeypatch.setattr(migration.settings, "environment", environment)
    monkeypatch.setattr(sys, "argv", ["content_storage_migration", mode, "--quiet"])
    if permission is None:
        monkeypatch.delenv("CONTENT_MIGRATION_ALLOW_PRODUCTION", raising=False)
    else:
        monkeypatch.setenv("CONTENT_MIGRATION_ALLOW_PRODUCTION", permission)
    session_factory = MagicMock()
    monkeypatch.setattr(session, "SessionLocal", session_factory)
    migrate = MagicMock(return_value={"categories": {}})
    monkeypatch.setattr(migration, "migrate", migrate)

    if not allowed:
        with pytest.raises(SystemExit) as exc:
            migration.main()
        assert exc.value.code == 2
        session_factory.assert_not_called()
        migrate.assert_not_called()
    else:
        assert migration.main() == 0
        assert migrate.call_args.kwargs["apply"] == (mode == "--apply")


@pytest.mark.parametrize(
    "enabled_flag",
    ["cron_enabled", "verified_content_cleanup_enabled", "content_expiration_apply_enabled"],
)
def test_apply_rejects_active_cleanup(monkeypatch, enabled_flag):
    for flag in ("cron_enabled", "verified_content_cleanup_enabled", "content_expiration_apply_enabled"):
        monkeypatch.setattr(migration.settings, flag, flag == enabled_flag)
    monkeypatch.setenv("CONTENT_MIGRATION_ALLOW_PRODUCTION", "true")
    db = MagicMock()
    with pytest.raises(RuntimeError, match="Disable CRON"):
        migration.migrate(db, apply=True)
    db.scalars.assert_not_called()
