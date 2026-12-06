"""Role-specific endpoints.

* Student: subjects and attendance.
* Teacher: classes, absent roll numbers per lecture, and the "most absent" report.

``require_role`` makes sure a student cannot call teacher endpoints (and the other way round);
the database policies enforce the same rule again.
"""
from __future__ import annotations

from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import data
from ..auth import CurrentUser, require_role
from ..schemas import AbsentIn, AttendanceIn, ClassIn, SubjectIn

router = APIRouter(tags=["roles"])


# ------------------------------------------------------------------ student
@router.get("/subjects")
def list_subjects(user: CurrentUser = Depends(require_role("student"))):
    return data.attendance_summary(user.db)


@router.post("/subjects", status_code=201)
def add_subject(body: SubjectIn, user: CurrentUser = Depends(require_role("student"))):
    rows = user.db.table("subjects").insert({**body.model_dump(), "user_id": user.id}).execute().data
    if not rows:
        raise HTTPException(500, "The subject could not be saved")
    return rows[0]


@router.delete("/subjects/{subject_id}")
def delete_subject(subject_id: str, user: CurrentUser = Depends(require_role("student"))):
    user.db.table("subjects").delete().eq("id", subject_id).execute()   # attendance rows cascade
    return {"deleted": True}


@router.post("/subjects/{subject_id}/attendance", status_code=201)
def mark_attendance(subject_id: str, body: AttendanceIn, user: CurrentUser = Depends(require_role("student"))):
    """Present / absent for one class. Percentage is always calculated from the saved records."""
    day = (body.date or Date.fromisoformat(data.today_str(user))).isoformat()
    if day > data.today_str(user):
        raise HTTPException(422, "You cannot mark attendance for a future date")
    owned = user.db.table("subjects").select("id").eq("id", subject_id).limit(1).execute().data
    if not owned:
        raise HTTPException(404, "Subject not found")
    rows = user.db.table("attendance_records").insert(
        {"user_id": user.id, "subject_id": subject_id, "date": day, "present": body.present}).execute().data
    if not rows:
        raise HTTPException(500, "Attendance could not be saved")
    summary = next((s for s in data.attendance_summary(user.db) if s["id"] == subject_id), None)
    return {"saved": rows[0], "summary": summary}


@router.get("/attendance/summary")
def attendance_summary(user: CurrentUser = Depends(require_role("student"))):
    return data.attendance_summary(user.db)


# ------------------------------------------------------------------ teacher: classes
@router.get("/classes")
def list_classes(user: CurrentUser = Depends(require_role("teacher"))):
    return user.db.table("classes").select("*").order("name").execute().data or []


@router.post("/classes", status_code=201)
def add_class(body: ClassIn, user: CurrentUser = Depends(require_role("teacher"))):
    rows = user.db.table("classes").insert({**body.model_dump(), "user_id": user.id}).execute().data
    if not rows:
        raise HTTPException(500, "The class could not be saved")
    return rows[0]


@router.delete("/classes/{class_id}")
def delete_class(class_id: str, user: CurrentUser = Depends(require_role("teacher"))):
    user.db.table("classes").delete().eq("id", class_id).execute()       # its absent records cascade
    return {"deleted": True}


# ------------------------------------------------------------------ teacher: absent students
@router.post("/absentees", status_code=201)
def save_absentees(body: AbsentIn, user: CurrentUser = Depends(require_role("teacher"))):
    """Save the absent roll numbers of one lecture. Saving the same class + date + lecture again updates it."""
    return data.save_absent(user, body.model_dump(mode="json"))


@router.get("/absentees")
def list_absentees(class_id: str | None = None, start: Date | None = Query(default=None, alias="from"),
                   end: Date | None = Query(default=None, alias="to"),
                   user: CurrentUser = Depends(require_role("teacher"))):
    q = user.db.table("absent_records").select("*")
    if class_id:
        q = q.eq("class_id", class_id)
    if start:
        q = q.gte("date", start.isoformat())
    if end:
        q = q.lte("date", end.isoformat())
    return q.order("date", desc=True).execute().data or []


@router.delete("/absentees/{record_id}")
def delete_absentees(record_id: str, user: CurrentUser = Depends(require_role("teacher"))):
    user.db.table("absent_records").delete().eq("id", record_id).execute()
    return {"deleted": True}


@router.get("/absentees/report")
def absentees_report(period: str = Query(default="month", pattern="^(week|month|7|30|all)$"),
                     class_id: str | None = None, user: CurrentUser = Depends(require_role("teacher"))):
    """Which roll numbers are absent the most (per class and subject) for a week, month, last 7/30 days or all time."""
    return data.absent_report(user, period, class_id)
