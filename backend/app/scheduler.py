"""Server-side reminder processing.

A browser timer stops when the tab is closed, so reminders are processed here instead:
every minute the job finds due rows in ``reminders``, creates an in-app notification and,
if the user turned on email reminders, sends an email. Each reminder is "claimed" first
(pending -> processing) so it can never be delivered twice, even with several workers.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from .db import SCHEMAS, service_client, service_mode_db
from .mailer import send_email
from .services.reminders import humanize_minutes

log = logging.getLogger("scheduler")


def process_due_reminders(db=None, mailer=send_email, now: datetime | None = None, profile_db=None) -> int:
    """Deliver every reminder that is due. Returns how many were handled.

    Without arguments it checks the student, teacher and general schemas one after another.
    Profiles (email settings) are read from the shared `public` schema.
    """
    if db is None:
        pub = service_client()
        return sum(process_due_reminders(service_mode_db(role), mailer, now, pub) for role in SCHEMAS)
    profile_db = profile_db or db
    now = now or datetime.now(timezone.utc)
    due = (db.table("reminders")
           .select("id,user_id,event_id,remind_at,events(title,date,start_time,end_time,remind_minutes)")
           .eq("status", "pending").lte("remind_at", now.isoformat()).limit(200).execute().data or [])
    handled = 0
    for r in due:
        claimed = db.table("reminders").update({"status": "processing"}).eq("id", r["id"]).eq("status", "pending").execute().data
        if not claimed:
            continue  # another worker took it
        ev = r.get("events") or {}
        try:
            title = ev.get("title", "Your event")
            minutes = ev.get("remind_minutes") or 0
            when = f"{ev.get('date', '')} {str(ev.get('start_time', ''))[:5]}".strip()
            heading = f"{title} starts in {humanize_minutes(minutes)}" if minutes else f"{title} is coming up"
            db.table("notifications").insert({"user_id": r["user_id"], "title": heading, "body": when,
                                              "kind": "reminder", "link": "calendar"}).execute()
            profile = (profile_db.table("profiles").select("name,email_notify,notify_email").eq("id", r["user_id"]).limit(1).execute().data or [{}])[0]
            error = None
            if profile.get("email_notify") and profile.get("notify_email"):
                sent, error = mailer(profile["notify_email"], f"Reminder: {heading}",
                                     f"Hi {profile.get('name') or ''},\n\n{heading}.\nWhen: {when}\n\n- Smart Calendar AI")
                status = "sent" if sent else "failed"
            else:
                status = "sent"  # in-app notification only
            db.table("reminders").update({"status": status, "sent_at": datetime.now(timezone.utc).isoformat(),
                                          "error": error}).eq("id", r["id"]).execute()
        except Exception as exc:
            log.exception("Reminder %s failed", r["id"])
            db.table("reminders").update({"status": "failed", "error": str(exc)[:300]}).eq("id", r["id"]).execute()
        handled += 1
    return handled


def start_scheduler():
    from apscheduler.schedulers.background import BackgroundScheduler

    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(process_due_reminders, "interval", seconds=60, max_instances=1, coalesce=True, id="reminders")
    scheduler.start()
    return scheduler
