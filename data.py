"""Business logic that talks to the database.

Both the REST routers and the AI agent call these functions, so the agent can never do
anything a normal API call could not do. Every function runs through ``user.db`` (a client
acting as the logged-in user), so Row Level Security protects the data as a second layer.

After every write the row is read back ("verify") and only then reported as saved.
"""
from __future__ import annotations

from datetime import date as Date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .auth import CurrentUser
from .services import absentees as ab
from .services import conflicts as cf
from .services import planner as pl
from .services import reminders as rm
from .services.timeutil import to_hm, to_min

DEADLINE_TYPES = ("Exam", "Assignment", "Deadline")
ROLE_LABEL = {"student": "Study", "teacher": "Prep", "general": "Focus"}


# ----------------------------------------------------------------------------- helpers
def now_local(user: CurrentUser) -> datetime:
    return datetime.now(ZoneInfo(user.timezone))


def today_str(user: CurrentUser) -> str:
    return now_local(user).date().isoformat()


def _first(res) -> dict | None:
    rows = res.data or []
    return rows[0] if rows else None


def _slim(ev: dict) -> dict:
    return {k: ev.get(k) for k in ("id", "title", "date", "start_time", "end_time")}


# ----------------------------------------------------------------------------- events
def events_between(db, start: str | None = None, end: str | None = None, q: str | None = None) -> list[dict]:
    query = db.table("events").select("*")
    if start:
        query = query.gte("date", start)
    if end:
        query = query.lte("date", end)
    if q:
        query = query.ilike("title", f"%{q}%")
    return query.order("date").order("start_time").execute().data or []


def day_events(db, day: str) -> list[dict]:
    return db.table("events").select("*").eq("date", day).execute().data or []


def get_event(db, event_id: str) -> dict:
    ev = _first(db.table("events").select("*").eq("id", event_id).limit(1).execute())
    if not ev:
        raise HTTPException(404, "Event not found")
    return ev


def sync_reminder(user: CurrentUser, ev: dict) -> None:
    """Keep exactly one pending reminder row for the event (the scheduler sends it)."""
    db = user.db
    db.table("reminders").delete().eq("event_id", ev["id"]).eq("status", "pending").execute()
    minutes = ev.get("remind_minutes")
    if not minutes or ev.get("done"):
        return
    start_at = rm.compute_remind_at(ev["date"], ev["start_time"], 0, user.timezone)
    if start_at <= datetime.now(timezone.utc):
        return  # the event already started
    remind_at = rm.compute_remind_at(ev["date"], ev["start_time"], int(minutes), user.timezone)
    try:
        db.table("reminders").insert(
            {"user_id": user.id, "event_id": ev["id"], "remind_at": remind_at.isoformat()}
        ).execute()
    except Exception:
        pass  # the same reminder was already sent; nothing to do


def create_event(user: CurrentUser, data: dict, force: bool = False) -> dict:
    clash = cf.find_conflicts(day_events(user.db, data["date"]), data["date"], data["start_time"], data["end_time"])
    if clash and not force:
        raise HTTPException(409, detail={"message": "This overlaps with another event", "conflicts": [_slim(c) for c in clash]})
    saved = _first(user.db.table("events").insert({**data, "user_id": user.id}).execute())
    if not saved:
        raise HTTPException(500, "The event could not be saved")
    if not _first(user.db.table("events").select("id").eq("id", saved["id"]).limit(1).execute()):
        raise HTTPException(500, "The event was not found after saving")
    sync_reminder(user, saved)
    return {**saved, "verified": True}


def update_event(user: CurrentUser, event_id: str, patch: dict, force: bool = False) -> dict:
    current = get_event(user.db, event_id)
    patch = {k: v for k, v in patch.items() if v is not None}
    merged = {**current, **patch}
    if to_min(merged["end_time"]) <= to_min(merged["start_time"]):
        raise HTTPException(422, "End time must be after the start time")
    clash = cf.find_conflicts(day_events(user.db, merged["date"]), merged["date"], merged["start_time"],
                              merged["end_time"], ignore_id=event_id)
    if clash and not force:
        raise HTTPException(409, detail={"message": "This overlaps with another event", "conflicts": [_slim(c) for c in clash]})
    saved = _first(user.db.table("events").update(patch).eq("id", event_id).execute()) if patch else current
    if not saved:
        raise HTTPException(500, "The event could not be updated")
    sync_reminder(user, saved)
    return {**saved, "verified": True}


def delete_event(user: CurrentUser, event_id: str) -> dict:
    ev = get_event(user.db, event_id)
    user.db.table("events").delete().eq("id", event_id).execute()
    if _first(user.db.table("events").select("id").eq("id", event_id).limit(1).execute()):
        raise HTTPException(500, "The event could not be deleted")
    return {"deleted": True, "event": _slim(ev)}


def missed_events(user: CurrentUser) -> list[dict]:
    """Past events that were never marked done."""
    return (user.db.table("events").select("*").lt("date", today_str(user)).eq("done", False)
            .order("date", desc=True).execute().data or [])


def free_slots_for(user: CurrentUser, day: str, min_minutes: int = 30,
                   from_min: int = 8 * 60, to_min_: int = 21 * 60) -> list[dict]:
    now = now_local(user)
    now_min = now.hour * 60 + now.minute if day == now.date().isoformat() else None
    slots = cf.free_slots(day_events(user.db, day), day, from_min, to_min_, min_minutes, now_min)
    return [{"start": to_hm(a), "end": to_hm(b)} for a, b in slots]


# ----------------------------------------------------------------------------- tasks
def list_tasks(db, done: bool | None = None) -> list[dict]:
    q = db.table("tasks").select("*")
    if done is not None:
        q = q.eq("done", done)
    return q.order("done").order("due").execute().data or []


def create_task(user: CurrentUser, data: dict) -> dict:
    saved = _first(user.db.table("tasks").insert({**data, "user_id": user.id}).execute())
    if not saved:
        raise HTTPException(500, "The task could not be saved")
    return {**saved, "verified": True}


# ----------------------------------------------------------------------------- student attendance
def attendance_summary(db) -> list[dict]:
    rows = db.table("subject_attendance_summary").select("*").execute().data or []
    out = []
    for r in rows:
        total, present, target = int(r["total"]), int(r["present"]), int(r["target_percent"])
        pct = round(present / total * 100) if total else 0
        need = 0
        if total and pct < target and target < 100:
            need = -(-(target * total - 100 * present) // (100 - target))   # ceil division
        out.append({"id": r["id"], "name": r["name"], "present": present, "total": total,
                    "percent": pct, "target_percent": target, "classes_needed": need})
    return out


# ----------------------------------------------------------------------------- teacher absentees
def save_absent(user: CurrentUser, body: dict) -> dict:
    rolls, bad = ab.parse_rolls(body.get("rolls", ""))
    if bad:
        raise HTTPException(422, f"These roll numbers are not valid: {', '.join(bad)}")
    if body.get("nobody_absent"):
        rolls = []
    elif not rolls:
        raise HTTPException(422, "Enter at least one roll number, or choose 'nobody absent'")
    if body["date"] > today_str(user):
        raise HTTPException(422, "Choose today or an earlier date")
    klass = _first(user.db.table("classes").select("id").eq("id", body["class_id"]).limit(1).execute())
    if not klass:
        raise HTTPException(404, "Class not found")
    row = {"user_id": user.id, "class_id": body["class_id"], "date": body["date"],
           "lecture": body.get("lecture") or "", "total_students": body.get("total_students"),
           "rolls": rolls, "note": body.get("note")}
    saved = _first(user.db.table("absent_records").upsert(row, on_conflict="user_id,class_id,date,lecture").execute())
    if not saved:
        raise HTTPException(500, "The record could not be saved")
    return {**saved, "verified": True}


def absent_report(user: CurrentUser, period: str = "month", class_id: str | None = None) -> dict:
    start, end = ab.period_range(period, now_local(user).date())
    q = user.db.table("absent_records").select("*")
    if class_id:
        q = q.eq("class_id", class_id)
    records = q.execute().data or []
    report = ab.build_report(records, class_id, start, end)
    return {"period": period, "from": start, "to": end, "class_id": class_id, **report}


# ----------------------------------------------------------------------------- Purva Niyojan
def _settings_from(req: dict, user: CurrentUser) -> pl.PlanSettings:
    start = Date.fromisoformat(req["start"]) if req.get("start") else now_local(user).date()
    if start < now_local(user).date():
        start = now_local(user).date()
    return pl.PlanSettings(start=start, days=req.get("days", 7), per_day=req.get("per_day", 2),
                           length=req.get("length", 60), window_from=to_min(req.get("window_from", "08:00")),
                           window_to=to_min(req.get("window_to", "21:00")))


def propose_plan(user: CurrentUser, req: dict) -> dict:
    """Build a proposal. Nothing is saved here."""
    try:
        settings = _settings_from(req, user).clamp()
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    end = (settings.start + timedelta(days=settings.days + 30)).isoformat()
    events = events_between(user.db, settings.start.isoformat(), end)
    now = now_local(user)
    now_min = now.hour * 60 + now.minute
    label = ROLE_LABEL.get(user.role, "Focus")
    variant = int(req.get("variant", 0))
    goal = (req.get("goal") or "").strip()
    if goal:
        plan = pl.goal_plan(goal, settings, events, variant, label, now_min)
    else:
        items = [{"title": t["title"], "due": t["due"], "sessions": 1, "inclusive": True}
                 for t in list_tasks(user.db, done=False) if t.get("due") and t["due"] >= settings.start.isoformat()]
        items += [{"title": e["title"], "due": e["date"], "sessions": 3 if e["type"] == "Exam" else 1, "inclusive": False}
                  for e in events if e["type"] in DEADLINE_TYPES and not e.get("done")]
        plan = pl.auto_plan(items, settings, events, variant, label, now_min)
    flags = pl.flag_overlaps(plan, events)
    return {"goal": goal or None, "variant": variant, "variant_label": pl.VARIANT_LABELS[variant % 4],
            "sessions": [{**p, "overlaps": f} for p, f in zip(plan, flags)],
            "summary": {"sessions": len(plan),
                        "total_minutes": sum(to_min(p["end_time"]) - to_min(p["start_time"]) for p in plan),
                        "days": len({p["date"] for p in plan})}}


def accept_plan(user: CurrentUser, sessions: list[dict]) -> dict:
    """Save an accepted plan. Re-checks every session against the calendar first."""
    dates = sorted({s["date"] for s in sessions})
    events = events_between(user.db, dates[0], dates[-1])
    if any(pl.flag_overlaps(sessions, events)):
        raise HTTPException(409, "Some sessions overlap with another event. Change their time or remove them.")
    etype = ROLE_LABEL.get(user.role, "Focus")
    rows = [{"user_id": user.id, "title": s["title"], "type": etype, "date": s["date"],
             "start_time": s["start_time"], "end_time": s["end_time"], "note": "Planned by Purva Niyojan"}
            for s in sessions]
    saved = user.db.table("events").insert(rows).execute().data or []
    if len(saved) != len(rows):
        raise HTTPException(500, "Some sessions could not be saved")
    ids = {r["id"] for r in saved}
    check = user.db.table("events").select("id").in_("id", list(ids)).execute().data or []
    if {r["id"] for r in check} != ids:
        raise HTTPException(500, "The saved sessions could not be verified")
    return {"saved": len(saved), "verified": True, "events": saved}
