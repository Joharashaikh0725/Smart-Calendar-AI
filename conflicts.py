"""Conflict detection and free-slot calculation for the calendar."""
from __future__ import annotations

from typing import Iterable, Mapping

from .timeutil import to_min


def overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    """True when two [start, end) minute ranges overlap."""
    return a_start < b_end and a_end > b_start


def find_conflicts(events: Iterable[Mapping], date: str, start: str, end: str,
                   ignore_id: str | None = None) -> list[Mapping]:
    """Return the events on `date` that overlap with start-end."""
    s, e = to_min(start), to_min(end)
    out = []
    for ev in events:
        if ignore_id and str(ev.get("id")) == str(ignore_id):
            continue
        if str(ev["date"])[:10] != str(date)[:10]:
            continue
        if overlaps(s, e, to_min(ev["start_time"]), to_min(ev["end_time"])):
            out.append(ev)
    return out


def free_slots(events: Iterable[Mapping], date: str, from_min: int = 8 * 60,
               to_min_: int = 21 * 60, min_len: int = 30,
               now_min: int | None = None) -> list[tuple[int, int]]:
    """Free [start, end) windows on `date`.

    `now_min` (minutes since midnight) can be passed for "today" so that slots
    in the past are skipped. Windows shorter than `min_len` are dropped.
    """
    start_from = from_min
    if now_min is not None:
        start_from = max(from_min, ((now_min // 60) + 1) * 60)
    busy = sorted(
        (to_min(ev["start_time"]), to_min(ev["end_time"]))
        for ev in events if str(ev["date"])[:10] == str(date)[:10]
    )
    slots: list[tuple[int, int]] = []
    cursor = start_from
    for s, e in busy:
        if s - cursor >= min_len and cursor < to_min_:
            slots.append((cursor, min(s, to_min_)))
        cursor = max(cursor, e)
    if to_min_ - cursor >= min_len:
        slots.append((cursor, to_min_))
    return [(a, b) for a, b in slots if b > a and b - a >= min_len]
