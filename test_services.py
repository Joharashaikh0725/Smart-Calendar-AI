"""Unit tests for the pure-Python logic (no database or network needed).

Run from the backend folder:  python -m unittest discover -s tests -v
"""
import unittest
from datetime import date, datetime, timezone

from app.services import absentees, conflicts, holidays, planner, reminders
from app.services.timeutil import to_hm, to_min


def ev(i, d, s, e):
    return {"id": i, "date": d, "start_time": s, "end_time": e}


class TimeUtil(unittest.TestCase):
    def test_roundtrip(self):
        self.assertEqual(to_min("09:30"), 570)
        self.assertEqual(to_min("09:30:00"), 570)
        self.assertEqual(to_hm(570), "09:30")


class Conflicts(unittest.TestCase):
    EVENTS = [ev("a", "2026-11-02", "10:00", "11:00"), ev("b", "2026-11-02", "14:00", "15:30")]

    def test_overlap_detected(self):
        found = conflicts.find_conflicts(self.EVENTS, "2026-11-02", "10:30", "11:30")
        self.assertEqual([c["id"] for c in found], ["a"])

    def test_touching_is_not_overlap(self):
        self.assertEqual(conflicts.find_conflicts(self.EVENTS, "2026-11-02", "11:00", "12:00"), [])

    def test_ignore_self_when_editing(self):
        self.assertEqual(conflicts.find_conflicts(self.EVENTS, "2026-11-02", "10:00", "11:00", ignore_id="a"), [])

    def test_other_day_ignored(self):
        self.assertEqual(conflicts.find_conflicts(self.EVENTS, "2026-11-03", "10:00", "11:00"), [])

    def test_free_slots(self):
        slots = conflicts.free_slots(self.EVENTS, "2026-11-02")
        self.assertEqual(slots, [(480, 600), (660, 840), (930, 1260)])

    def test_free_slots_skip_past_hours(self):
        slots = conflicts.free_slots(self.EVENTS, "2026-11-02", now_min=12 * 60 + 10)
        self.assertEqual(slots[0][0], 13 * 60)


class Planner(unittest.TestCase):
    EVENTS = [ev("a", "2026-11-02", "17:00", "18:30")]

    def settings(self, **kw):
        base = dict(start=date(2026, 11, 2), days=3, per_day=2, length=60,
                    window_from=17 * 60, window_to=21 * 60)
        base.update(kw)
        return planner.PlanSettings(**base)

    def test_respects_window_length_and_existing_events(self):
        plan = planner.goal_plan("DBMS", self.settings(), self.EVENTS)
        self.assertEqual(len(plan), 6)
        for p in plan:
            self.assertGreaterEqual(to_min(p["start_time"]), 17 * 60)
            self.assertLessEqual(to_min(p["end_time"]), 21 * 60)
            self.assertEqual(to_min(p["end_time"]) - to_min(p["start_time"]), 60)
        self.assertFalse(any(planner.flag_overlaps(plan, self.EVENTS)))
        self.assertTrue(plan[0]["title"].endswith("(1/6)"))

    def test_variants_differ(self):
        s = self.settings(window_from=8 * 60, window_to=21 * 60)
        plans = [planner.goal_plan("X", s, [], v) for v in range(4)]
        sigs = [tuple((p["date"], p["start_time"]) for p in pl) for pl in plans]
        # variants 1 and 2 always differ from the original; variant 3 can coincide with
        # the original when the earlier half of the window starts at the same time.
        self.assertNotEqual(sigs[1], sigs[0])
        self.assertNotEqual(sigs[2], sigs[0])
        self.assertGreaterEqual(len(set(sigs)), 3)

    def test_bad_window_rejected(self):
        with self.assertRaises(ValueError):
            planner.goal_plan("X", self.settings(window_from=900, window_to=600), [])

    def test_limits_are_clamped(self):
        s = self.settings(days=999, per_day=50, length=5)
        s.clamp()
        self.assertEqual((s.days, s.per_day, s.length), (60, 6, 15))

    def test_auto_plan_uses_deadlines(self):
        items = [{"title": "OS assignment", "due": "2026-11-03", "sessions": 1, "inclusive": True},
                 {"title": "DBMS exam", "due": "2026-11-04", "sessions": 3, "inclusive": False}]
        plan = planner.auto_plan(items, self.settings(days=3), [])
        self.assertEqual(len(plan), 4)
        # the exam sessions must all land before the exam day
        self.assertTrue(all(p["date"] < "2026-11-04" for p in plan if "DBMS" in p["title"]))
        self.assertTrue(all(p["date"] <= "2026-11-03" for p in plan if "OS" in p["title"]))

    def test_overlap_flag(self):
        plan = [{"date": "2026-11-02", "start_time": "17:30", "end_time": "18:30", "title": "x"}]
        self.assertTrue(planner.flag_overlaps(plan, self.EVENTS)[0])


class Absentees(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(absentees.parse_rolls("3, 12, 15-18, 27"), ([3, 12, 15, 16, 17, 18, 27], []))
        self.assertEqual(absentees.parse_rolls("18-15"), ([15, 16, 17, 18], []))
        self.assertEqual(absentees.parse_rolls("5 5 5"), ([5], []))
        self.assertEqual(absentees.parse_rolls("abc 0 1000"), ([], ["abc", "0", "1000"]))

    def test_report_ranking_and_flags(self):
        recs = [
            {"class_id": "c1", "date": "2026-11-02", "rolls": [3, 7]},
            {"class_id": "c1", "date": "2026-11-03", "rolls": [7]},
            {"class_id": "c1", "date": "2026-11-04", "rolls": [7, 12]},
            {"class_id": "c1", "date": "2026-11-05", "rolls": []},
            {"class_id": "c2", "date": "2026-11-05", "rolls": [3]},
        ]
        r = absentees.build_report(recs, class_id="c1")
        self.assertEqual(r["lectures"], 4)
        self.assertEqual(r["ranking"][0],
                         {"roll": 7, "absences": 3, "lectures": 4, "percent": 75, "needs_attention": True})
        self.assertFalse(next(x for x in r["ranking"] if x["roll"] == 3)["needs_attention"])
        self.assertEqual(r["total_absences"], 5)
        self.assertEqual(r["distinct_students"], 3)

    def test_date_filter_and_periods(self):
        recs = [{"class_id": "c1", "date": "2026-10-20", "rolls": [1]},
                {"class_id": "c1", "date": "2026-11-03", "rolls": [2]}]
        self.assertEqual(absentees.build_report(recs, start="2026-11-01", end="2026-11-30")["lectures"], 1)
        self.assertEqual(absentees.period_range("week", date(2026, 11, 4)), ("2026-11-02", "2026-11-08"))
        self.assertEqual(absentees.period_range("month", date(2026, 2, 10)), ("2026-02-01", "2026-02-28"))
        self.assertEqual(absentees.period_range("7", date(2026, 11, 7)), ("2026-11-01", "2026-11-07"))
        self.assertEqual(absentees.period_range("all", date(2026, 11, 7)), (None, None))


class Holidays(unittest.TestCase):
    def test_good_friday_any_year(self):
        for y, expected in [(2024, "2024-03-29"), (2025, "2025-04-18"), (2026, "2026-04-03"),
                            (2027, "2027-03-26"), (2028, "2028-04-14"), (2030, "2030-04-19")]:
            self.assertEqual(holidays.good_friday(y).isoformat(), expected)

    def test_year_list(self):
        names = {h["name"]: h["date"] for h in holidays.holidays_for_year(2026)}
        self.assertEqual(names["Diwali"], "2026-11-08")
        self.assertEqual(names["Republic Day"], "2026-01-26")
        self.assertIn("Good Friday", names)
        far = {h["name"] for h in holidays.holidays_for_year(2040)}
        self.assertIn("Independence Day", far)
        self.assertNotIn("Diwali", far)   # lunar dates are only stored for 2025-2027


class Reminders(unittest.TestCase):
    def test_remind_at_utc(self):
        # 10:00 IST minus 30 min = 09:30 IST = 04:00 UTC
        r = reminders.compute_remind_at("2026-11-02", "10:00", 30, "Asia/Kolkata")
        self.assertEqual(r, datetime(2026, 11, 2, 4, 0, tzinfo=timezone.utc))

    def test_humanize(self):
        self.assertEqual([reminders.humanize_minutes(m) for m in (10, 60, 120, 1440)],
                         ["10 min", "1 hour", "2 hours", "1 day"])


if __name__ == "__main__":
    unittest.main()
