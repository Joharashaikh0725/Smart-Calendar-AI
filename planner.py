"""Purva Niyojan: builds a proposed schedule from free time.

The functions are pure (no database access): the caller passes the user's
existing events and gets back a list of *proposed* sessions. Nothing is saved
until the user accepts the plan.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable, Mapping

from .conflicts import find_conflicts, free_slots, overlaps
from .timeutil import add_days, iso, to_hm, to_min

VARIANT_LABELS = [
    "Your chosen times",
    "Later part of your time window",
    "Latest slots first",
    "Earlier part of your time window",
]


@dataclass
class PlanSettings:
    start: date
    days: int = 7
    per_day: int = 2
    length: int = 60            # minutes
    window_from: int = 8 * 60   # minutes since midnight
    window_to: int = 21 * 60
    gap: int = 15               # minutes between two sessions on one day

    def clamp(self) -> "PlanSettings":
        self.days = max(1, min(60, int(self.days)))
        self.per_day = max(1, min(6, int(self.per_day)))
        self.length = max(15, min(240, int(self.length)))
        if self.window_to <= self.window_from:
            raise ValueError("The free time window must end after it starts.")
        return self


def _window_for_variant(s: PlanSettings, variant: int) -> tuple[int, int]:
    a, b = s.window_from, s.window_to
    mid = round((a + (b - a) / 2) / 5) * 5
    if variant == 1 and b - mid >= s.length:
        return mid, b
    if variant == 3 and mid - a >= s.length:
        return a, mid
    return a, b


def _starts_in_slot(a: int, b: int, length: int, gap: int, reverse: bool) -> list[int]:
    if reverse:
        out, s = [], b - length
        while s >= a:
            out.append(s)
            s -= length + gap
        return out
    out, s = [], a
    while s + length <= b:
        out.append(s)
        s += length + gap
    return out


def _slots_for_day(events: Iterable[Mapping], day: date, s: PlanSettings,
                   variant: int, now_min: int | None) -> list[tuple[int, int]]:
    w0, w1 = _window_for_variant(s, variant)
    slots = free_slots(events, iso(day), w0, w1, 30, now_min if day == date.today() else None)
    if variant == 2:
        slots.reverse()
    return slots


def goal_plan(goal: str, settings: PlanSettings, events: list[Mapping],
              variant: int = 0, label: str = "Study", now_min: int | None = None) -> list[dict]:
    """Spread `per_day` sessions over `days` days, only inside free time."""
    s = settings.clamp()
    out: list[dict] = []
    for i in range(s.days):
        day = add_days(s.start, i)
        placed = 0
        for a, b in _slots_for_day(events, day, s, variant, now_min):
            for start in _starts_in_slot(a, b, s.length, s.gap, variant == 2):
                if placed >= s.per_day:
                    break
                out.append({"date": iso(day), "start_time": to_hm(start),
                            "end_time": to_hm(start + s.length), "title": f"{label}: {goal}"})
                placed += 1
            if placed >= s.per_day:
                break
    out.sort(key=lambda x: (x["date"], x["start_time"]))
    for n, item in enumerate(out, 1):
        item["title"] += f" ({n}/{len(out)})"
    return out


def auto_plan(items: list[dict], settings: PlanSettings, events: list[Mapping],
              variant: int = 0, label: str = "Study", now_min: int | None = None) -> list[dict]:
    """Plan from deadlines.

    `items` look like {"title", "due" (YYYY-MM-DD), "sessions", "inclusive"}.
    Tasks are inclusive (can be worked on the due day), exams are not.
    """
    s = settings.clamp()
    todo = sorted(({**i, "left": i.get("sessions", 1)} for i in items), key=lambda x: x["due"])
    out: list[dict] = []
    for i in range(s.days):
        day = add_days(s.start, i)
        d = iso(day)
        placed = 0
        for a, b in _slots_for_day(events, day, s, variant, now_min):
            for start in _starts_in_slot(a, b, s.length, s.gap, variant == 2):
                if placed >= s.per_day:
                    break
                idx = next((k for k, it in enumerate(todo)
                            if it["left"] > 0 and (it["due"] >= d if it.get("inclusive", True) else it["due"] > d)), None)
                if idx is None:
                    break
                it = todo.pop(idx)
                it["left"] -= 1
                todo.append(it)        # rotate so several subjects share the days
                placed += 1
                out.append({"date": d, "start_time": to_hm(start),
                            "end_time": to_hm(start + s.length), "title": f"{label}: {it['title']}"})
    out.sort(key=lambda x: (x["date"], x["start_time"]))
    return out


def flag_overlaps(plan: list[dict], events: list[Mapping]) -> list[bool]:
    """For each proposed session: does it clash with an existing event or another session?"""
    flags = []
    for i, p in enumerate(plan):
        clash = bool(find_conflicts(events, p["date"], p["start_time"], p["end_time"]))
        if not clash:
            clash = any(
                j != i and q["date"] == p["date"] and overlaps(
                    to_min(p["start_time"]), to_min(p["end_time"]),
                    to_min(q["start_time"]), to_min(q["end_time"]))
                for j, q in enumerate(plan))
        flags.append(clash)
    return flags
