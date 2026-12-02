"""Generate a low-frequency GitHub Actions schedule from private dotenv settings.

Only schedule expressions are read; credentials never enter the workflow.
Supported UTC schedules: numeric minute, hour or */N or *, and * * *.
"""
import argparse
import re
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
JOBS = [
    [
        "backup",
        "CRON_BACKUP_SCHEDULE"
    ],
    [
        "expire-content",
        "CRON_CONTENT_EXPIRATION_SCHEDULE"
    ],
    [
        "payment-reminders",
        "CRON_PAYMENT_REMINDERS_SCHEDULE"
    ],
    [
        "retention-notifications",
        "CRON_EXPIRATION_NOTIFICATIONS_SCHEDULE"
    ],
    [
        "trash-cleanup",
        "CRON_TRASH_CLEANUP_SCHEDULE"
    ],
    ["security-alerts", "CRON_SECURITY_ALERTS_SCHEDULE"],
    ["security-cleanup", "CRON_SECURITY_CLEANUP_SCHEDULE"]
]
TEMPLATE = ROOT / "scripts" / "voicedocs-cron.yml.in"
OUTPUT = ROOT / ".github" / "workflows" / "voicedocs-cron.yml"


def validate_schedule(value):
    # Restrict to predictable daily/hourly schedules; reject interpolation,
    # shell/YAML injection, seconds, and sub-hourly polling.
    if not isinstance(value, str):
        raise ValueError("Every schedule must be specified")
    match = re.fullmatch(r"([0-9]{1,2}) ([*]|[0-9]{1,2}|[*]/[0-9]{1,2}) [*] [*] [*]", value.strip())
    if not match:
        raise ValueError("Use minute hour * * * (hour may be * or */N)")
    minute, hour = match.groups()
    if int(minute) > 59:
        raise ValueError("Minute must be 0..59")
    if hour.startswith("*/"):
        step = int(hour[2:])
        if not 1 <= step <= 23:
            raise ValueError("Hour step must be 1..23")
        hour = "*" if step == 1 else f"*/{step}"
    elif hour != "*":
        if int(hour) > 23:
            raise ValueError("Hour must be 0..23")
        hour = str(int(hour))
    return f"{int(minute)} {hour} * * *"


def render(values, template):
    schedules = [(job, validate_schedule(values.get(key, {"CRON_SECURITY_ALERTS_SCHEDULE": "17 * * * *", "CRON_SECURITY_CLEANUP_SCHEDULE": "45 20 * * *"}.get(key)))) for job, key in JOBS]
    if len({schedule for _, schedule in schedules}) != len(schedules):
        raise ValueError("Each job needs a distinct cron expression")
    expression = "inputs.job || (" + " || ".join(
        f"github.event.schedule == '{schedule}' && '{job}'"
        for job, schedule in schedules
    ) + " || 'unknown')"
    return (template.replace("@@SCHEDULES@@", "\n".join(
        f"    - cron: '{schedule}'" for _, schedule in schedules))
        .replace("@@JOB_EXPRESSION@@", expression)
        .replace("@@CASES@@", "\n".join(
            f"              '{schedule}') job={job} ;;" for job, schedule in schedules)))


def default_env_file(root=ROOT):
    preferred = root / "env" / ".env.cron"
    legacy = root / ".env.cron"
    return legacy if not preferred.exists() and legacy.is_file() else preferred


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=default_env_file())
    parser.add_argument("--check", action="store_true", help="Verify generated workflow without writing")
    args = parser.parse_args()
    if not args.env_file.is_file():
        parser.error("CRON env file missing; copy env/.env.cron.example to env/.env.cron")
    try:
        result = render(dotenv_values(args.env_file, interpolate=False), TEMPLATE.read_text(encoding="utf-8"))
    except ValueError as exc:
        parser.error(str(exc))
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != result:
            parser.error("Generated workflow is out of date")
        print("CRON workflow matches schedule configuration")
    else:
        OUTPUT.write_text(result, encoding="utf-8", newline="\n")
        print("Updated .github/workflows/voicedocs-cron.yml (UTC schedules only)")


if __name__ == "__main__":
    main()
