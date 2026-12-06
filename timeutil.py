"""Small helpers for working with "HH:MM" strings and minute offsets."""
from __future__ import annotations

from datetime import date, datetime, timedelta


def to_min(hhmm: str) -> int:
    """'09:30' or '09:30:00' -> 570."""
    parts = str(hhmm).split(":")
    return int(parts[0]) * 60 + int(parts[1])


def to_hm(minutes: int) -> str:
    """570 -> '09:30'."""
    minutes = max(0, min(int(minutes), 24 * 60 - 1))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def parse_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def iso(d: date) -> str:
    return d.isoformat()


def add_days(d: date, n: int) -> date:
    return d + timedelta(days=n)
