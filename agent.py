"""AI Agent.

The model never touches the database. It can only call the tools below, and every tool runs the
same checked functions as the normal REST API (``app.data``) as the logged-in user, so Row Level
Security still applies. Flow: understand -> fetch authorized data -> validate and check conflicts
-> ask for confirmation when needed -> execute -> verify -> reply with the real result.
"""
from __future__ import annotations

import json
from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException

from .. import data
from ..auth import CurrentUser, get_current_user
from ..config import get_settings
from ..schemas import ChatIn, EventIn, TaskIn
from ..services.holidays import holidays_for_year

router = APIRouter(prefix="/agent", tags=["agent"])

MAX_STEPS = 6

SYSTEM = """You are the AI agent inside Smart Calendar AI, a calendar app for students, teachers and general users.
The user's role is {role}. Today is {today} (weekday {weekday}) and the user's timezone is {tz}.

Rules:
- Use the tools for anything about the user's data or for any change. Never invent events, tasks or numbers.
- Only say something was saved, changed or deleted if the tool result has ok=true. If a tool returns an error or a conflict, tell the user exactly that. Never claim success after a failure.
- Resolve words like "tomorrow" or "Saturday" into real dates (YYYY-MM-DD) and use 24-hour HH:MM times. If the date or time is missing, ask one short question.
- Before deleting anything, or making a big change, ask the user to confirm. Only call delete_event with confirmed=true after the user clearly said yes in this conversation.
- If create_event or update_event reports a conflict, show the clash and ask whether to save anyway (then retry with force=true).
- propose_plan only proposes; tell the user the plan is not saved until they accept it in Purva Niyojan.
- Reply in the same language style as the user (English, Hindi or Hinglish). Keep answers short and clear.
"""

_TOOLS = [
    {"name": "create_event", "description": "Create a calendar event after checking for conflicts.",
     "input_schema": {"type": "object", "properties": {
         "title": {"type": "string"}, "type": {"type": "string"},
         "date": {"type": "string", "description": "YYYY-MM-DD"},
         "start_time": {"type": "string", "description": "HH:MM 24h"}, "end_time": {"type": "string", "description": "HH:MM 24h"},
         "remind_minutes": {"type": "integer", "enum": [10, 30, 60, 1440]},
         "force": {"type": "boolean", "description": "Save even if it overlaps (only after the user agreed)"}},
         "required": ["title", "date", "start_time", "end_time"]}},
    {"name": "search_events", "description": "Find events by text and/or date range.",
     "input_schema": {"type": "object", "properties": {
         "query": {"type": "string"}, "from_date": {"type": "string"}, "to_date": {"type": "string"}}}},
    {"name": "update_event", "description": "Change an existing event (move, rename, mark done).",
     "input_schema": {"type": "object", "properties": {
         "event_id": {"type": "string"}, "title": {"type": "string"}, "date": {"type": "string"},
         "start_time": {"type": "string"}, "end_time": {"type": "string"}, "done": {"type": "boolean"},
         "force": {"type": "boolean"}}, "required": ["event_id"]}},
    {"name": "delete_event", "description": "Delete an event. Requires the user's confirmation.",
     "input_schema": {"type": "object", "properties": {
         "event_id": {"type": "string"}, "confirmed": {"type": "boolean"}}, "required": ["event_id", "confirmed"]}},
    {"name": "create_task", "description": "Create a task.",
     "input_schema": {"type": "object", "properties": {
         "title": {"type": "string"}, "due": {"type": "string"}, "priority": {"type": "string", "enum": ["High", "Medium", "Low"]}},
         "required": ["title"]}},
    {"name": "list_tasks", "description": "List pending or completed tasks.",
     "input_schema": {"type": "object", "properties": {"done": {"type": "boolean"}}}},
    {"name": "find_free_slots", "description": "Free time on a date, from existing commitments.",
     "input_schema": {"type": "object", "properties": {
         "date": {"type": "string"}, "min_minutes": {"type": "integer"}}, "required": ["date"]}},
    {"name": "create_reminder", "description": "Set the reminder time of an event (minutes before it starts).",
     "input_schema": {"type": "object", "properties": {
         "event_id": {"type": "string"}, "remind_minutes": {"type": "integer", "enum": [10, 30, 60, 1440]}},
         "required": ["event_id", "remind_minutes"]}},
    {"name": "propose_plan", "description": "Propose (do not save) a schedule for a goal using free time.",
     "input_schema": {"type": "object", "properties": {
         "goal": {"type": "string"}, "days": {"type": "integer"}, "per_day": {"type": "integer"},
         "length": {"type": "integer", "description": "minutes per session"},
         "window_from": {"type": "string"}, "window_to": {"type": "string"}}}},
    {"name": "list_missed_events", "description": "Past events that were not completed.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "list_holidays", "description": "Indian holidays for a year.",
     "input_schema": {"type": "object", "properties": {"year": {"type": "integer"}}, "required": ["year"]}},
    {"name": "get_attendance_summary", "description": "Student only: attendance percentage per subject.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_absent_report", "description": "Teacher only: which roll numbers are absent the most.",
     "input_schema": {"type": "object", "properties": {
         "period": {"type": "string", "enum": ["week", "month", "7", "30", "all"]}, "class_id": {"type": "string"}}}},
]
_ROLE_ONLY = {"get_attendance_summary": "student", "get_absent_report": "teacher"}


def tools_for(role: str) -> list[dict]:
    return [t for t in _TOOLS if _ROLE_ONLY.get(t["name"], role) == role]


def run_tool(user: CurrentUser, name: str, args: dict) -> dict:
    """Execute one tool. Always returns a JSON-able dict with ``ok``; never raises."""
    if _ROLE_ONLY.get(name, user.role) != user.role:
        return {"ok": False, "error": "This tool is not available for your role"}
    try:
        if name == "create_event":
            payload = EventIn(**{k: v for k, v in args.items() if k != "force"}).model_dump(mode="json")
            return {"ok": True, "event": data.create_event(user, payload, bool(args.get("force")))}
        if name == "search_events":
            events = data.events_between(user.db, args.get("from_date"), args.get("to_date"), args.get("query"))
            return {"ok": True, "events": events[:30]}
        if name == "update_event":
            patch = {k: v for k, v in args.items() if k not in ("event_id", "force")}
            return {"ok": True, "event": data.update_event(user, args["event_id"], patch, bool(args.get("force")))}
        if name == "delete_event":
            ev = data.get_event(user.db, args["event_id"])
            if not args.get("confirmed"):
                return {"ok": False, "needs_confirmation": True,
                        "message": f"Ask the user to confirm deleting '{ev['title']}' on {ev['date']} {ev['start_time']}."}
            return {"ok": True, **data.delete_event(user, args["event_id"])}
        if name == "create_task":
            return {"ok": True, "task": data.create_task(user, TaskIn(**args).model_dump(mode="json"))}
        if name == "list_tasks":
            return {"ok": True, "tasks": data.list_tasks(user.db, args.get("done"))[:50]}
        if name == "find_free_slots":
            return {"ok": True, "date": args["date"], "slots": data.free_slots_for(user, args["date"], int(args.get("min_minutes", 30)))}
        if name == "create_reminder":
            ev = data.update_event(user, args["event_id"], {"remind_minutes": int(args["remind_minutes"])}, force=True)
            return {"ok": True, "event": ev}
        if name == "propose_plan":
            plan = data.propose_plan(user, {"goal": args.get("goal"), "days": args.get("days", 7),
                                            "per_day": args.get("per_day", 2), "length": args.get("length", 60),
                                            "window_from": args.get("window_from", "08:00"),
                                            "window_to": args.get("window_to", "21:00")})
            return {"ok": True, "saved": False, "plan": plan}
        if name == "list_missed_events":
            return {"ok": True, "events": data.missed_events(user)[:30]}
        if name == "list_holidays":
            return {"ok": True, "holidays": holidays_for_year(int(args["year"]))}
        if name == "get_attendance_summary":
            return {"ok": True, "subjects": data.attendance_summary(user.db)}
        if name == "get_absent_report":
            return {"ok": True, "report": data.absent_report(user, args.get("period", "month"), args.get("class_id"))}
        return {"ok": False, "error": f"Unknown tool: {name}"}
    except HTTPException as exc:
        return {"ok": False, "error": exc.detail, "status": exc.status_code}
    except Exception as exc:  # validation errors and anything unexpected
        return {"ok": False, "error": str(exc)}


@router.post("/chat")
def chat(body: ChatIn, user: CurrentUser = Depends(get_current_user)):
    s = get_settings()
    if not s.anthropic_api_key:
        raise HTTPException(503, "The AI agent is not configured. Set ANTHROPIC_API_KEY in the backend .env file.")
    import anthropic  # imported here so the rest of the API works without the package

    client = anthropic.Anthropic(api_key=s.anthropic_api_key)
    today = Date.fromisoformat(data.today_str(user))
    system = SYSTEM.format(role=user.role, today=today.isoformat(), weekday=today.strftime("%A"), tz=user.timezone)
    messages = [m for m in body.history if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
    messages.append({"role": "user", "content": body.message})

    actions: list[dict] = []
    for _ in range(MAX_STEPS):
        resp = client.messages.create(model=s.anthropic_model, max_tokens=1024, system=system,
                                      tools=tools_for(user.role), messages=messages)
        if resp.stop_reason != "tool_use":
            text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
            return {"reply": text or "Done.", "actions": actions}
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for block in resp.content:
            if getattr(block, "type", "") != "tool_use":
                continue
            out = run_tool(user, block.name, dict(block.input))
            actions.append({"tool": block.name, "ok": bool(out.get("ok"))})
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(out, default=str)})
        messages.append({"role": "user", "content": results})
    return {"reply": "I could not finish that. Please try a simpler request.", "actions": actions}
