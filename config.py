"""Settings are read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

try:  # python-dotenv is optional; real environment variables always win
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    return default if raw is None else raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    supabase_anon_key: str
    supabase_service_key: str
    cors_origins: list[str]
    max_upload_mb: int
    user_quota_mb: int
    anthropic_api_key: str
    anthropic_model: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    mail_from: str
    scheduler_enabled: bool


# Storage space one user may use, per mode (matches the numbers shown in the frontend).
# Set USER_QUOTA_MB in .env to use one value for every mode instead.
MODE_QUOTA_MB = {"student": 1024, "teacher": 2048, "general": 512}


def quota_mb_for(role: str) -> int:
    s = get_settings()
    return s.user_quota_mb if s.user_quota_mb > 0 else MODE_QUOTA_MB.get(role, 512)


@lru_cache
def get_settings() -> Settings:
    return Settings(
        supabase_url=os.getenv("SUPABASE_URL", ""),
        supabase_anon_key=os.getenv("SUPABASE_ANON_KEY", ""),
        supabase_service_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""),
        cors_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5500,http://127.0.0.1:5500").split(",") if o.strip()],
        max_upload_mb=int(os.getenv("MAX_UPLOAD_MB", "50")),
        user_quota_mb=int(os.getenv("USER_QUOTA_MB", "0")),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
        smtp_host=os.getenv("SMTP_HOST", ""),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_user=os.getenv("SMTP_USER", ""),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        mail_from=os.getenv("MAIL_FROM", os.getenv("SMTP_USER", "")),
        scheduler_enabled=_bool("SCHEDULER_ENABLED", True),
    )
