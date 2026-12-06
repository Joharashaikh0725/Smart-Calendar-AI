"""Authentication: verify the Supabase access token and load the saved role.

The browser logs in with Supabase Auth and sends ``Authorization: Bearer <access_token>``
to every API call. The backend:

1. asks Supabase Auth to validate the token,
2. loads the user's profile (the role is saved in the ``profiles`` table, not in the URL),
3. gives every request a database client that runs *as that user* (RLS applies).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from fastapi import Depends, Header, HTTPException

from .db import SCHEMAS, mode_db, service_client, user_client


@dataclass
class CurrentUser:
    id: str
    email: str
    role: str
    name: str
    timezone: str
    token: str
    db: Any  # database handle for this user's MODE schema (student / teacher / general), acting as the user
    profile: dict
    pub: Any = None  # handle for the shared `public` schema (profiles, holidays), acting as the user


def get_current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        auth_user = service_client().auth.get_user(token).user
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    if auth_user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    pub = user_client(token)
    rows = pub.table("profiles").select("*").eq("id", auth_user.id).limit(1).execute().data
    if not rows:
        raise HTTPException(status_code=403, detail="Profile not found. Register again.")
    profile = rows[0]
    if profile["role"] not in SCHEMAS:
        raise HTTPException(status_code=403, detail="Unknown role on this profile")
    return CurrentUser(
        id=str(auth_user.id),
        email=auth_user.email or "",
        role=profile["role"],
        name=profile.get("name") or "",
        timezone=profile.get("timezone") or "Asia/Kolkata",
        token=token,
        db=mode_db(token, profile["role"]),
        profile=profile,
        pub=pub,
    )


def require_role(*roles: str) -> Callable[[CurrentUser], CurrentUser]:
    """Dependency factory: only the listed roles may call the endpoint."""

    def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail=f"This feature is only for: {', '.join(roles)}")
        return user

    return checker
