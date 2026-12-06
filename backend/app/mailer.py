"""Send email through any SMTP server (Gmail app password, Brevo, Resend SMTP, ...)."""
from __future__ import annotations

import smtplib
from email.message import EmailMessage

from .config import get_settings


def send_email(to: str, subject: str, body: str) -> tuple[bool, str | None]:
    """Returns (sent, error). If SMTP is not configured nothing is sent and an explanation is returned."""
    s = get_settings()
    if not (s.smtp_host and s.mail_from):
        return False, "SMTP is not configured"
    msg = EmailMessage()
    msg["From"] = s.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        if s.smtp_port == 465:
            with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20) as server:
                if s.smtp_user:
                    server.login(s.smtp_user, s.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as server:
                server.starttls()
                if s.smtp_user:
                    server.login(s.smtp_user, s.smtp_password)
                server.send_message(msg)
        return True, None
    except Exception as exc:  # network, auth ...
        return False, str(exc)[:300]
