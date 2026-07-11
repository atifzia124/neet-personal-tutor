"""Pluggable transactional email (biology-beta 10.1).

`ConsoleEmailSender` (default) logs the email — perfect for dev/beta and tests, no
SMTP needed. `SmtpEmailSender` sends for real when SMTP settings are provided. The
container picks one based on config, so the auth flows never know the difference.
"""

from __future__ import annotations

import smtplib
from email.mime.text import MIMEText
from typing import Protocol

from app.core.logging import get_logger

_log = get_logger(__name__)


class EmailSender(Protocol):
    async def send(self, *, to: str, subject: str, body: str) -> None: ...


class ConsoleEmailSender:
    """Logs the email instead of sending. Links are visible in the app logs so a
    solo builder can complete flows during a beta without an email provider."""

    name = "console"

    async def send(self, *, to: str, subject: str, body: str) -> None:
        _log.info("email_console", to=to, subject=subject, body=body)


class SmtpEmailSender:
    name = "smtp"

    def __init__(
        self, host: str, port: int, username: str, password: str, sender: str
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._sender = sender

    async def send(self, *, to: str, subject: str, body: str) -> None:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = self._sender
        msg["To"] = to
        # Simple, synchronous send — fine at beta volume; move to a queue at scale.
        with smtplib.SMTP(self._host, self._port) as server:
            server.starttls()
            server.login(self._username, self._password)
            server.sendmail(self._sender, [to], msg.as_string())
        _log.info("email_sent", to=to, subject=subject)
