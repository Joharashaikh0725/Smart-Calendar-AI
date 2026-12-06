"""Supabase clients.

* ``user_client(token)``  - acts *as the logged-in user*. Row Level Security (RLS) in the
  database is enforced, so a user can never read or write another user's rows even if
  the backend code had a bug.
* ``service_client()``    - uses the service-role key and bypasses RLS. It is only used for
  server-side jobs (reminder scheduler) and for validating access tokens. Never expose
  this key to the browser.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from supabase import Client, create_client

from .config import get_settings


def user_client(token: str) -> Client:
    s = get_settings()
    client = create_client(s.supabase_url, s.supabase_anon_key)
    client.postgrest.auth(token)
    return client


# The three modes are kept in three PostgreSQL schemas of the same Supabase project
# (see database/supabase/). Shared data (profiles, extra holidays) stays in `public`.
SCHEMAS = ("student", "teacher", "general")


class ModeDB:
    """A database handle bound to ONE mode's schema.

    ``.table(name)`` reads/writes the tables of that schema only (student, teacher or general),
    ``.storage`` is the Supabase Storage API (the bucket is chosen with ``bucket_for(role)``).
    """

    def __init__(self, client: Client, schema: str):
        if schema not in SCHEMAS:
            raise ValueError(f"Unknown mode schema: {schema}")
        self.schema = schema
        self.client = client
        self._pg = client.postgrest.schema(schema)

    def table(self, name: str):
        return self._pg.from_(name)

    @property
    def storage(self) -> Any:
        return self.client.storage


def bucket_for(role: str) -> str:
    """Every mode has its own private storage bucket: student-files, teacher-files, general-files."""
    return f"{role}-files"


def mode_db(token: str, role: str) -> ModeDB:
    """Acts as the logged-in user inside the schema of their mode (RLS applies)."""
    return ModeDB(user_client(token), role)


def service_mode_db(role: str) -> ModeDB:
    """Server-side access to one mode's schema (bypasses RLS - only for jobs like reminders)."""
    s = get_settings()
    return ModeDB(create_client(s.supabase_url, s.supabase_service_key), role)


@lru_cache
def service_client() -> Client:
    s = get_settings()
    return create_client(s.supabase_url, s.supabase_service_key)
