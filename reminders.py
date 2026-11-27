"""Reminder time calculation (timezone aware)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .timeutil import parse_date, to_min


def compute_remind_at(date_str: str, start_time: str, remind_minutes: int,
                      tz_name: str = "Asia/Kolkata") -> datetime:
    """UTC moment at which the reminder should fire."""
    tz = ZoneInfo(tz_name)
    d = parse_date(date_str)
    start_local = datetime(d.year, d.month, d.day, tzinfo=tz) + timedelta(minutes=to_min(start_time))
    return (start_local - timedelta(minutes=remind_minutes)).astimezone(timezone.utc)


def humanize_minutes(minutes: int) -> str:
    if minutes >= 1440 and minutes % 1440 == 0:
        n = minutes // 1440
        return f"{n} day" + ("s" if n > 1 else "")
    if minutes >= 60 and minutes % 60 == 0:
        n = minutes // 60
        return f"{n} hour" + ("s" if n > 1 else "")
    return f"{minutes} min"
