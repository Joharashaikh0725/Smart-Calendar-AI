"""Teacher feature: roll-number parsing and "who is absent the most" reports."""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, timedelta
from typing import Iterable, Mapping

_TOKEN = re.compile(r"^(\d{1,3})(?:-(\d{1,3}))?$")


def parse_rolls(text: str) -> tuple[list[int], list[str]]:
    """'3, 12, 15-18' -> ([3, 12, 15, 16, 17, 18], []). Returns (rolls, invalid_tokens)."""
    rolls: set[int] = set()
    bad: list[str] = []
    for token in re.split(r"[\s,;]+", text or ""):
        if not token:
            continue
        m = _TOKEN.match(token)
        if not m:
            bad.append(token)
            continue
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        if b < a:
            a, b = b, a
        if a < 1 or b > 999 or b - a > 200:
            bad.append(token)
            continue
        rolls.update(range(a, b + 1))
    return sorted(rolls), bad


def period_range(period: str, today: date) -> tuple[str | None, str | None]:
    """week = this Mon-Sun, month = this calendar month, '7'/'30' = last N days, all = no limit."""
    if period == "week":
        start = today - timedelta(days=today.weekday())
        return start.isoformat(), (start + timedelta(days=6)).isoformat()
    if period == "month":
        start = today.replace(day=1)
        nxt = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start.isoformat(), (nxt - timedelta(days=1)).isoformat()
    if period in ("7", "30"):
        return (today - timedelta(days=int(period) - 1)).isoformat(), today.isoformat()
    return None, None


def build_report(records: Iterable[Mapping], class_id: str | None = None,
                 start: str | None = None, end: str | None = None) -> dict:
    """Rank roll numbers by how often they were absent.

    A roll number is flagged "needs attention" when absent in at least 2
    lectures and in 30% or more of the lectures recorded.
    """
    recs = [
        r for r in records
        if (not class_id or str(r["class_id"]) == str(class_id))
        and (not start or str(r["date"]) >= start)
        and (not end or str(r["date"]) <= end)
    ]
    lectures = len(recs)
    counts: Counter = Counter()
    for r in recs:
        counts.update(set(r.get("rolls") or []))
    ranking = []
    for roll, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        pct = round(n / lectures * 100) if lectures else 0
        ranking.append({"roll": roll, "absences": n, "lectures": lectures, "percent": pct,
                        "needs_attention": n >= 2 and pct >= 30})
    total = sum(counts.values())
    return {
        "lectures": lectures,
        "total_absences": total,
        "average_absent_per_lecture": round(total / lectures, 1) if lectures else 0,
        "distinct_students": len(counts),
        "ranking": ranking,
    }
