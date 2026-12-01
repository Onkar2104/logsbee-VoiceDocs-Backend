from app.core.env_paths import preferred_env_file, resolve_env_files
from scripts.generate_cron_workflow import default_env_file


def test_new_folder_is_default_without_existing_files(tmp_path):
    assert resolve_env_files(tmp_path, {}) == (
        tmp_path / "env" / ".env", tmp_path / "env" / ".env.cron")
    assert default_env_file(tmp_path) == tmp_path / "env" / ".env.cron"


def test_legacy_root_files_still_work(tmp_path):
    for filename in (".env", ".env.cron"):
        (tmp_path / filename).touch()
    assert resolve_env_files(tmp_path, {}) == (
        tmp_path / ".env", tmp_path / ".env.cron")
    assert default_env_file(tmp_path) == tmp_path / ".env.cron"


def test_new_folder_wins_over_legacy_files(tmp_path):
    (tmp_path / "env").mkdir()
    for filename in (".env", ".env.cron"):
        (tmp_path / filename).touch()
        (tmp_path / "env" / filename).touch()
    assert resolve_env_files(tmp_path, {}) == (
        tmp_path / "env" / ".env", tmp_path / "env" / ".env.cron")
    assert default_env_file(tmp_path) == tmp_path / "env" / ".env.cron"


def test_partial_folder_migration_keeps_other_legacy_file(tmp_path):
    (tmp_path / "env").mkdir()
    (tmp_path / "env" / ".env").touch()
    (tmp_path / ".env.cron").touch()
    assert resolve_env_files(tmp_path, {}) == (
        tmp_path / "env" / ".env", tmp_path / ".env.cron")


def test_explicit_production_selection_is_isolated(tmp_path):
    production = tmp_path / "env" / ".env.production"
    assert resolve_env_files(tmp_path, {"VOICEDOCS_ENV_FILE": str(production)}) == (production,)


def test_explicit_cron_override_is_honored(tmp_path):
    production = tmp_path / "env" / ".env.production"
    cron = tmp_path / "env" / ".env.cron.production"
    assert resolve_env_files(tmp_path, {
        "VOICEDOCS_ENV_FILE": str(production),
        "VOICEDOCS_CRON_ENV_FILE": str(cron),
    }) == (production, cron)
