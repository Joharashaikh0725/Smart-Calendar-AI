"""Profile, notifications, private diary, bills and file storage (notes / certificates / bill copies)."""
from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException

from ..auth import CurrentUser, get_current_user, require_role
from ..config import get_settings, quota_mb_for
from ..db import bucket_for
from ..schemas import BillIn, DiaryIn, EmailSettingsIn, FileMetaIn, ThemeIn, UploadUrlIn

router = APIRouter(tags=["personal"])

ALLOWED_EXT = {"pdf", "png", "jpg", "jpeg", "doc", "docx", "txt"}
# what each mode may store (its own table + bucket): students keep notes and certificates, teachers notes, general users bill copies
ALLOWED_CATEGORIES = {"student": {"Notes", "Certificate"}, "teacher": {"Notes"}, "general": {"Bill"}}


# ------------------------------------------------------------------ profile
@router.get("/me")
def me(user: CurrentUser = Depends(get_current_user)):
    """The saved role decides which dashboard the frontend opens."""
    p = user.profile
    return {"id": user.id, "email": user.email, "name": user.name, "role": user.role,
            "dashboard": f"/{user.role}/home", "timezone": user.timezone,
            "email_notify": p.get("email_notify", False), "notify_email": p.get("notify_email"),
            "theme": p.get("theme") or {}}


@router.put("/me/email-settings")
def email_settings(body: EmailSettingsIn, user: CurrentUser = Depends(get_current_user)):
    rows = (user.pub or user.db).table("profiles").update(
        {"email_notify": body.enabled, "notify_email": body.address}).eq("id", user.id).execute().data
    if not rows:
        raise HTTPException(500, "Could not save the email settings")
    return {"email_notify": rows[0]["email_notify"], "notify_email": rows[0]["notify_email"]}


@router.put("/me/theme")
def theme(body: ThemeIn, user: CurrentUser = Depends(get_current_user)):
    rows = (user.pub or user.db).table("profiles").update({"theme": body.model_dump()}).eq("id", user.id).execute().data
    return rows[0]["theme"] if rows else {}


# ------------------------------------------------------------------ notifications
@router.get("/notifications")
def notifications(unread_only: bool = False, user: CurrentUser = Depends(get_current_user)):
    q = user.db.table("notifications").select("*")
    if unread_only:
        q = q.eq("read", False)
    return q.order("created_at", desc=True).limit(100).execute().data or []


@router.post("/notifications/read-all")
def read_all(user: CurrentUser = Depends(get_current_user)):
    user.db.table("notifications").update({"read": True}).eq("read", False).execute()
    return {"ok": True}


@router.post("/notifications/{notification_id}/read")
def read_one(notification_id: str, user: CurrentUser = Depends(get_current_user)):
    user.db.table("notifications").update({"read": True}).eq("id", notification_id).execute()
    return {"ok": True}


# ------------------------------------------------------------------ diary (private: RLS, only the owner)
@router.get("/diary")
def list_diary(user: CurrentUser = Depends(get_current_user)):
    return (user.db.table("diary_entries").select("*").order("pinned", desc=True)
            .order("date", desc=True).execute().data or [])


@router.post("/diary", status_code=201)
def add_diary(body: DiaryIn, user: CurrentUser = Depends(get_current_user)):
    row = {k: v for k, v in body.model_dump(mode="json").items() if v is not None}
    rows = user.db.table("diary_entries").insert({**row, "user_id": user.id}).execute().data
    if not rows:
        raise HTTPException(500, "The entry could not be saved")
    return rows[0]


@router.put("/diary/{entry_id}")
def edit_diary(entry_id: str, body: DiaryIn, user: CurrentUser = Depends(get_current_user)):
    row = {k: v for k, v in body.model_dump(mode="json").items() if v is not None}
    rows = user.db.table("diary_entries").update(row).eq("id", entry_id).execute().data
    if not rows:
        raise HTTPException(404, "Entry not found")
    return rows[0]


@router.delete("/diary/{entry_id}")
def delete_diary(entry_id: str, user: CurrentUser = Depends(get_current_user)):
    user.db.table("diary_entries").delete().eq("id", entry_id).execute()
    return {"deleted": True}


# ------------------------------------------------------------------ bills (general dashboard)
@router.get("/bills")
def list_bills(user: CurrentUser = Depends(require_role("general"))):
    return user.db.table("bills").select("*").order("due_date").execute().data or []


@router.post("/bills", status_code=201)
def add_bill(body: BillIn, user: CurrentUser = Depends(require_role("general"))):
    rows = user.db.table("bills").insert({**body.model_dump(mode="json"), "user_id": user.id}).execute().data
    if not rows:
        raise HTTPException(500, "The bill could not be saved")
    return rows[0]


@router.delete("/bills/{bill_id}")
def delete_bill(bill_id: str, user: CurrentUser = Depends(require_role("general"))):
    user.db.table("bills").delete().eq("id", bill_id).execute()
    return {"deleted": True}


# ------------------------------------------------------------------ files (private bucket)
def _safe_name(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "file"
    return base[-120:]


@router.post("/files/upload-url")
def upload_url(body: UploadUrlIn, user: CurrentUser = Depends(get_current_user)):
    """Step 1: get a signed upload URL. The browser then uploads the file straight to Supabase Storage."""
    s = get_settings()
    ext = body.filename.rsplit(".", 1)[-1].lower() if "." in body.filename else ""
    if ext not in ALLOWED_EXT:
        raise HTTPException(422, f"Allowed file types: {', '.join(sorted(ALLOWED_EXT))}")
    if body.size > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(422, f"Files can be at most {s.max_upload_mb} MB")
    used = sum(int(r.get("size") or 0) for r in (user.db.table("notes").select("size").execute().data or []))
    quota = quota_mb_for(user.role)
    if used + body.size > quota * 1024 * 1024:
        raise HTTPException(422, f"Storage full: you have used {used // 1048576} MB of your {quota} MB")
    path = f"{user.id}/{uuid.uuid4().hex}-{_safe_name(body.filename)}"
    signed = user.db.storage.from_(bucket_for(user.role)).create_signed_upload_url(path)
    return {"path": path, "signed_upload": signed}


@router.post("/files", status_code=201)
def save_file_meta(body: FileMetaIn, user: CurrentUser = Depends(get_current_user)):
    """Step 2: after the upload succeeds, save the file's details so it shows up in the app."""
    if not body.path.startswith(f"{user.id}/"):
        raise HTTPException(403, "You can only save files from your own folder")
    if body.category not in ALLOWED_CATEGORIES[user.role]:
        raise HTTPException(422, f"A {user.role} account can store: {', '.join(sorted(ALLOWED_CATEGORIES[user.role]))}")
    row = {"user_id": user.id, "title": body.title, "category": body.category, "sub_category": body.sub_category,
           "subject_id": body.subject_id, "file_path": body.path, "file_name": body.path.split("/", 1)[1].split("-", 1)[-1],
           "mime": body.mime, "size": body.size}
    rows = user.db.table("notes").insert(row).execute().data
    if not rows:
        raise HTTPException(500, "The file details could not be saved")
    return rows[0]


@router.get("/files")
def list_files(category: str | None = None, subject_id: str | None = None,
               user: CurrentUser = Depends(get_current_user)):
    q = user.db.table("notes").select("*")
    if category:
        q = q.eq("category", category)
    if subject_id:
        q = q.eq("subject_id", subject_id)
    return q.order("created_at", desc=True).execute().data or []


@router.get("/files/{file_id}/download")
def download_url(file_id: str, user: CurrentUser = Depends(get_current_user)):
    """A short-lived signed link (5 minutes) so the user can view or download the private file."""
    rows = user.db.table("notes").select("*").eq("id", file_id).limit(1).execute().data
    if not rows:
        raise HTTPException(404, "File not found")
    signed = user.db.storage.from_(bucket_for(user.role)).create_signed_url(rows[0]["file_path"], 300)
    return {"url": signed.get("signedURL") or signed.get("signedUrl"), "file_name": rows[0]["file_name"], "expires_in": 300}


@router.delete("/files/{file_id}")
def delete_file(file_id: str, user: CurrentUser = Depends(get_current_user)):
    rows = user.db.table("notes").select("*").eq("id", file_id).limit(1).execute().data
    if not rows:
        raise HTTPException(404, "File not found")
    user.db.storage.from_(bucket_for(user.role)).remove([rows[0]["file_path"]])
    user.db.table("notes").delete().eq("id", file_id).execute()
    return {"deleted": True}
