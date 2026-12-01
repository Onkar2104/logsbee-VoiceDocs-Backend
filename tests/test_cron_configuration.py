from pathlib import Path

import pytest
from dotenv import dotenv_values

from app.core.config import Settings, settings
from scripts.generate_cron_workflow import JOBS, OUTPUT, ROOT, TEMPLATE, render, validate_schedule


def test_default_workflow_matches_example():
    values = dotenv_values(ROOT / "env" / ".env.cron.example", interpolate=False)
    assert render(values, TEMPLATE.read_text(encoding="utf-8")) == OUTPUT.read_text(encoding="utf-8")


def test_schedule_changes_all_dispatch_mappings():
    values = dotenv_values(ROOT / "env" / ".env.cron.example", interpolate=False)
    values["CRON_BACKUP_SCHEDULE"] = "7 */3 * * *"
    values["CRON_SECRET"] = "never-embed-this-secret"
    generated = render(values, TEMPLATE.read_text(encoding="utf-8"))
    assert "'7 */6 * * *'" not in generated
    assert generated.count("'7 */3 * * *'") == 4
    assert "never-embed-this-secret" not in generated
    assert "@@" not in generated


@pytest.mark.parametrize("invalid", [None, "* * * * *", "60 0 * * *", "7 24 * * *",
                                    "7 */0 * * *", "7 0 * * *; echo bad", "7 0 * * MON"])
def test_invalid_schedule(invalid):
    with pytest.raises(ValueError):
        validate_schedule(invalid)


def test_duplicate_schedule_rejected():
    values = dotenv_values(ROOT / "env" / ".env.cron.example", interpolate=False)
    values[JOBS[1][1]] = values[JOBS[0][1]]
    with pytest.raises(ValueError, match="distinct"):
        render(values, TEMPLATE.read_text(encoding="utf-8"))


def test_dotenv_precedence_and_legacy_fallback(tmp_path, monkeypatch):
    app = tmp_path / ".env"
    cron = tmp_path / ".env.cron"
    app.write_text("CRON_ENABLED=true\nCRON_BACKUP_ENABLED=false\n", encoding="utf-8")
    cron.write_text("CRON_ENABLED=false\nCRON_BACKUP_ENABLED=true\n", encoding="utf-8")
    for name in ("CRON_ENABLED", "CRON_BACKUP_ENABLED", "cron_enabled", "cron_backup_enabled"):
        monkeypatch.delenv(name, raising=False)
    # Supply required application values explicitly, but leave CRON fields to
    # the real Pydantic settings sources. No database connection is opened.
    required = {name: getattr(settings, name) for name, field in Settings.model_fields.items()
                if field.is_required()}
    legacy = Settings(_env_file=(app, tmp_path / "missing"), **required)
    assert legacy.cron_enabled and not legacy.cron_backup_enabled
    split = Settings(_env_file=(app, cron), **required)
    assert not split.cron_enabled and split.cron_backup_enabled
    monkeypatch.setenv("CRON_ENABLED", "true")
    assert Settings(_env_file=(app, cron), **required).cron_enabled
