"""Indian holidays that work for any year.

* Fixed-date holidays are generated for every year.
* Good Friday is calculated from Easter (Gauss/Meeus algorithm), so it is right for any year.
* Lunar festivals (Diwali, Holi, Eid ...) have no simple formula; their dates are stored
  for 2025-2027 and should be extended (or loaded from the `holidays` table) for other years.
  Eid and Muharram can move by one day depending on moon sighting.
"""
from __future__ import annotations

from datetime import date, timedelta

FIXED = [
    ("01-26", "Republic Day", "National"),
    ("02-19", "Shivaji Jayanti", "Maharashtra"),
    ("04-14", "Ambedkar Jayanti", "National"),
    ("05-01", "Maharashtra Day", "Maharashtra"),
    ("08-15", "Independence Day", "National"),
    ("10-02", "Gandhi Jayanti", "National"),
    ("12-25", "Christmas", "Festival"),
]

MOVABLE = {
    2025: [("02-26", "Maha Shivratri"), ("03-14", "Holi"), ("03-31", "Eid-ul-Fitr"), ("04-06", "Ram Navami"),
           ("04-10", "Mahavir Jayanti"), ("05-12", "Buddha Purnima"), ("06-07", "Bakrid (Eid al-Adha)"),
           ("07-06", "Muharram"), ("08-16", "Janmashtami"), ("08-27", "Ganesh Chaturthi"),
           ("09-05", "Eid-e-Milad"), ("10-02", "Dussehra"), ("10-20", "Diwali"), ("11-05", "Guru Nanak Jayanti")],
    2026: [("02-15", "Maha Shivratri"), ("03-04", "Holi"), ("03-21", "Eid-ul-Fitr"), ("03-26", "Ram Navami"),
           ("03-31", "Mahavir Jayanti"), ("05-01", "Buddha Purnima"), ("05-27", "Bakrid (Eid al-Adha)"),
           ("06-26", "Muharram"), ("08-26", "Eid-e-Milad"), ("09-04", "Janmashtami"),
           ("09-14", "Ganesh Chaturthi"), ("10-20", "Dussehra"), ("11-08", "Diwali"), ("11-24", "Guru Nanak Jayanti")],
    2027: [("03-06", "Maha Shivratri"), ("03-10", "Eid-ul-Fitr"), ("03-22", "Holi"), ("04-15", "Ram Navami"),
           ("05-17", "Bakrid (Eid al-Adha)"), ("06-16", "Muharram"), ("08-16", "Eid-e-Milad"),
           ("08-25", "Janmashtami"), ("09-04", "Ganesh Chaturthi"), ("10-09", "Dussehra"),
           ("10-29", "Diwali"), ("11-14", "Guru Nanak Jayanti")],
}


def easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def good_friday(year: int) -> date:
    return easter(year) - timedelta(days=2)


def holidays_for_year(year: int) -> list[dict]:
    out = [{"date": f"{year}-{md}", "name": name, "kind": kind} for md, name, kind in FIXED]
    out += [{"date": f"{year}-{md}", "name": name, "kind": "Festival"} for md, name in MOVABLE.get(year, [])]
    out.append({"date": good_friday(year).isoformat(), "name": "Good Friday", "kind": "Festival"})
    return sorted(out, key=lambda h: (h["date"], h["name"]))
