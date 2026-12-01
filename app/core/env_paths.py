"""Resolve VoiceDocs dotenv paths without reading configuration or credentials."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def preferred_env_file(root: Path, filename: str) -> Path:
    """Prefer env/; support existing root-level private files during migration."""
    preferred = root / "env" / filename
    legacy = root / filename
    return legacy if not preferred.exists() and legacy.is_file() else preferred


def resolve_env_files(root=PROJECT_ROOT, environ=None):
    """Explicit app selection is isolated from the default local CRON file."""
    environ = os.environ if environ is None else environ
    app_override = environ.get("VOICEDOCS_ENV_FILE")
    cron_override = environ.get("VOICEDOCS_CRON_ENV_FILE")
    app = Path(app_override) if app_override else preferred_env_file(root, ".env")
    result = [app]
    if cron_override:
        result.append(Path(cron_override))
    elif not app_override:
        result.append(preferred_env_file(root, ".env.cron"))
    return tuple(result)
