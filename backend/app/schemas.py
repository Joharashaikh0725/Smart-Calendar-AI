"""Pydantic models for request bodies (validation happens before any database work)."""
from __future__ import annotations

import re
from datetime import date as Date
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$")

EVENT_TYPES = ["Exam", "Assignment", "Study", "Class", "Lecture", "Meeting", "Deadline", "Prep",
               "Appointment", "Travel", "Birthday", "Reminder", "Focus", "Other"]
REMIND_MINUTES = {10, 30, 60, 1440}


def _check_time(v: str) -> str:
    if not _TIME.match(v):
        raise ValueError("Time must look like HH:MM")
    return v[:5]


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    type: str = "Other"
    date: Date
    start_time: str
    end_time: str
    note: Optional[str] = Field(default=None, max_length=500)
    remind_minutes: Optional[int] = None
    done: bool = False

    @field_validator("start_time", "end_time")
    @classmethod
    def _times(cls, v: str) -> str:
        return _check_time(v)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Title is required")
        return v

    @field_validator("remind_minutes")
    @classmethod
    def _remind(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and v not in REMIND_MINUTES:
            raise ValueError("remind_minutes must be one of 10, 30, 60, 1440")
        return v

    @model_validator(mode="after")
    def _order(self):
        if self.end_time <= self.start_time:
            raise ValueError("End time must be after the start time")
        return self


class EventPatch(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    type: Optional[str] = None
    date: Optional[Date] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    note: Optional[str] = None
    remind_minutes: Optional[int] = None
    done: Optional[bool] = None

    @field_validator("start_time", "end_time")
    @classmethod
    def _times(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _check_time(v)


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    due: Optional[Date] = None
    priority: Literal["High", "Medium", "Low"] = "Medium"
    done: bool = False


class TaskPatch(BaseModel):
    title: Optional[str] = None
    due: Optional[Date] = None
    priority: Optional[Literal["High", "Medium", "Low"]] = None
    done: Optional[bool] = None


class SubjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    target_percent: int = Field(default=75, ge=1, le=100)


class AttendanceIn(BaseModel):
    present: bool
    date: Optional[Date] = None


class ClassIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)      # e.g. 11A
    subject: str = Field(min_length=1, max_length=80)   # e.g. Physics
    room: Optional[str] = Field(default=None, max_length=40)


class AbsentIn(BaseModel):
    class_id: str
    date: Date
    lecture: str = Field(default="", max_length=40)
    total_students: Optional[int] = Field(default=None, ge=1, le=500)
    rolls: str = ""                    # "3, 12, 15-18"
    nobody_absent: bool = False
    note: Optional[str] = Field(default=None, max_length=120)


class DiaryIn(BaseModel):
    title: str = Field(default="", max_length=80)
    text: str = Field(min_length=1, max_length=20000)
    mood: Optional[str] = Field(default=None, max_length=8)
    tags: list[str] = Field(default_factory=list, max_length=6)
    date: Optional[Date] = None
    pinned: bool = False


class BillIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    amount: Optional[float] = Field(default=None, ge=0)
    due_date: Optional[Date] = None
    paid: bool = False


class UploadUrlIn(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    size: int = Field(ge=1)


class FileMetaIn(BaseModel):
    path: str
    title: str = Field(min_length=1, max_length=120)
    category: Literal["Notes", "Certificate", "Bill"]
    sub_category: Optional[str] = Field(default=None, max_length=60)   # certificate type / bill name
    subject_id: Optional[str] = None
    mime: Optional[str] = None
    size: Optional[int] = None


class PlanRequest(BaseModel):
    goal: Optional[str] = Field(default=None, max_length=80)   # empty = plan from tasks and exams
    start: Optional[Date] = None
    days: int = Field(default=7, ge=1, le=60)
    per_day: int = Field(default=2, ge=1, le=6)
    length: int = Field(default=60, ge=15, le=240)
    window_from: str = "08:00"
    window_to: str = "21:00"
    variant: int = Field(default=0, ge=0, le=3)

    @field_validator("window_from", "window_to")
    @classmethod
    def _times(cls, v: str) -> str:
        return _check_time(v)


class PlanSession(BaseModel):
    date: Date
    start_time: str
    end_time: str
    title: str = Field(min_length=1, max_length=120)

    @field_validator("start_time", "end_time")
    @classmethod
    def _times(cls, v: str) -> str:
        return _check_time(v)


class PlanAccept(BaseModel):
    sessions: list[PlanSession] = Field(min_length=1, max_length=200)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[dict] = Field(default_factory=list, max_length=20)   # [{"role": "user"|"assistant", "content": str}]


class EmailSettingsIn(BaseModel):
    enabled: bool
    address: str = Field(max_length=200)

    @field_validator("address")
    @classmethod
    def _email(cls, v: str) -> str:
        if not re.match(r"^\S+@\S+\.\S+$", v):
            raise ValueError("Enter a valid email address")
        return v.strip()


class ThemeIn(BaseModel):
    accent: Optional[str] = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    sidebar: Optional[str] = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    mode: Literal["auto", "light", "dark"] = "auto"
