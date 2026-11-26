"""Pure scheduling rules for automatic payment reminders."""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def scheduled_events(due_date, offsets, send_time, now, consent_at, settings_at):
    """Yield eligible scheduled dates, newest first, with one-day catch-up."""
    if not consent_at or not settings_at:
        return
    now = now.astimezone(IST)
    if now.strftime("%H:%M") < send_time:
        return
    for age in (0, 1):
        day = now.date() - timedelta(days=age)
        if (day - due_date).days not in offsets:
            continue
        scheduled = datetime.fromisoformat(f"{day.isoformat()}T{send_time}").replace(tzinfo=IST)
        if scheduled > now:
            continue
        if consent_at > scheduled or settings_at > scheduled:
            return
        yield day
