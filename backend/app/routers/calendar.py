"""Calendar endpoints shared by all three roles: events, tasks, holidays and Purva Niyojan."""
from __future__ import annotations

from datetime import date as Date

from fastapi import APIRouter, Depends, Query

from .. import data
from ..auth import CurrentUser, get_current_user
from ..schemas import EventIn, EventPatch, PlanAccept, PlanRequest, TaskIn, TaskPatch
from ..services.holidays import holidays_for_year

router = APIRouter(tags=["calendar"])


# ------------------------------------------------------------------ events
@router.get("/events")
def list_events(start: Date | None = Query(default=None, alias="from"),
                end: Date | None = Query(default=None, alias="to"),
                q: str | None = None, user: CurrentUser = Depends(get_current_user)):
    return data.events_between(user.db, start.isoformat() if start else None, end.isoformat() if end else None, q)


@router.get("/events/missed")
def missed(user: CurrentUser = Depends(get_current_user)):
    """Past events that were not marked done (shown in the 'Missed' list)."""
    return data.missed_events(user)


@router.get("/events/free-slots")
def free_slots(day: Date, min_minutes: int = Query(default=30, ge=15, le=480),
               user: CurrentUser = Depends(get_current_user)):
    return {"date": day.isoformat(), "slots": data.free_slots_for(user, day.isoformat(), min_minutes)}


@router.post("/events", status_code=201)
def create_event(body: EventIn, force: bool = False, user: CurrentUser = Depends(get_current_user)):
    """Returns 409 with the clashing events unless ``force=true``."""
    return data.create_event(user, body.model_dump(mode="json"), force)


@router.patch("/events/{event_id}")
def update_event(event_id: str, body: EventPatch, force: bool = False, user: CurrentUser = Depends(get_current_user)):
    return data.update_event(user, event_id, body.model_dump(mode="json", exclude_none=True), force)


@router.post("/events/{event_id}/done")
def toggle_done(event_id: str, done: bool = True, user: CurrentUser = Depends(get_current_user)):
    return data.update_event(user, event_id, {"done": done}, force=True)


@router.delete("/events/{event_id}")
def delete_event(event_id: str, user: CurrentUser = Depends(get_current_user)):
    return data.delete_event(user, event_id)


# ------------------------------------------------------------------ tasks
@router.get("/tasks")
def list_tasks(done: bool | None = None, user: CurrentUser = Depends(get_current_user)):
    return data.list_tasks(user.db, done)


@router.post("/tasks", status_code=201)
def create_task(body: TaskIn, user: CurrentUser = Depends(get_current_user)):
    return data.create_task(user, body.model_dump(mode="json"))


@router.patch("/tasks/{task_id}")
def update_task(task_id: str, body: TaskPatch, user: CurrentUser = Depends(get_current_user)):
    patch = body.model_dump(mode="json", exclude_none=True)
    rows = user.db.table("tasks").update(patch).eq("id", task_id).execute().data if patch else []
    if not rows:
        from fastapi import HTTPException
        raise HTTPException(404, "Task not found")
    return rows[0]


@router.delete("/tasks/{task_id}")
def delete_task(task_id: str, user: CurrentUser = Depends(get_current_user)):
    user.db.table("tasks").delete().eq("id", task_id).execute()
    return {"deleted": True}


# ------------------------------------------------------------------ holidays
@router.get("/holidays")
def holidays(year: int = Query(ge=2000, le=2100), user: CurrentUser = Depends(get_current_user)):
    """Built-in Indian holidays plus any extra rows from the `holidays` table."""
    out = holidays_for_year(year)
    extra = ((user.pub or user.db).table("holidays").select("date,name,kind").gte("date", f"{year}-01-01")
             .lte("date", f"{year}-12-31").execute().data or [])
    seen = {(h["date"], h["name"]) for h in out}
    out += [h for h in extra if (h["date"], h["name"]) not in seen]
    return sorted(out, key=lambda h: (h["date"], h["name"]))


# ------------------------------------------------------------------ Purva Niyojan
@router.post("/planner/propose")
def propose(body: PlanRequest, user: CurrentUser = Depends(get_current_user)):
    """Build a proposed plan. Nothing is saved. Call again with variant=1..3 to see another plan."""
    return data.propose_plan(user, body.model_dump(mode="json"))


@router.post("/planner/accept", status_code=201)
def accept(body: PlanAccept, user: CurrentUser = Depends(get_current_user)):
    """Save the plan the user accepted (re-checks overlaps, then verifies what was saved)."""
    return data.accept_plan(user, body.model_dump(mode="json")["sessions"])
