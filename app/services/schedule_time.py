from datetime import datetime, timezone

from app.config import Config


def scheduled_time(value: str) -> datetime:
    scheduled = datetime.fromisoformat(value)

    if scheduled.tzinfo is None:
        scheduled = scheduled.replace(tzinfo=Config.SCHEDULE_TIMEZONE)

    return scheduled.astimezone(timezone.utc)


def format_schedule_time(now: datetime) -> str:
    local = now.astimezone(Config.SCHEDULE_TIMEZONE).replace(tzinfo=None)

    return local.isoformat(timespec="microseconds")
