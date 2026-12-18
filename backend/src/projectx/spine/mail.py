"""Outgoing email over SMTP (works with Mailpit locally and with SES, Postmark, Resend… in production).

Product email (verification, resets, founder briefings) is rendered from templates and sent
from a background job so a slow mail server never slows a request down.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr
from pathlib import Path
from typing import Any

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape

from projectx.settings import Settings

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
_env = Environment(loader=FileSystemLoader(TEMPLATES_DIR), autoescape=select_autoescape(["html"]), enable_async=False)


class RecipientRefused(Exception):
    """The address doesn't exist or refuses mail for good: sending again won't help."""


@dataclass(frozen=True)
class Attachment:
    filename: str
    mime: str  # e.g. "text/calendar"
    data: bytes
    params: dict[str, str] = field(default_factory=dict)  # e.g. {"method": "REQUEST"} for invitations


def render(template: str, **context: Any) -> str:
    return _env.get_template(template).render(**context)


class Mailer:
    def __init__(self, settings: Settings) -> None:
        self._s = settings

    def build(
        self,
        *,
        to: str,
        subject: str,
        html: str,
        text: str,
        from_addr: str | None = None,
        reply_to: str | None = None,
        headers: dict[str, str] | None = None,
        attachments: list[Attachment] | None = None,
    ) -> EmailMessage:
        message = EmailMessage()
        sender_name, sender_email = parseaddr(from_addr or self._s.email_from)
        message["From"] = formataddr((sender_name, sender_email))
        message["To"] = to
        message["Subject"] = " ".join(subject.split())  # a line break here would be refused as a header injection
        message["Date"] = formatdate(localtime=False)
        message["Message-ID"] = make_msgid(domain=sender_email.split("@")[-1] or "projectx.local")
        if reply_to:
            message["Reply-To"] = reply_to
        for key, value in (headers or {}).items():
            message[key] = value
        message.set_content(text)
        message.add_alternative(html, subtype="html")
        for a in attachments or []:
            maintype, _, subtype = a.mime.partition("/")
            message.add_attachment(a.data, maintype=maintype, subtype=subtype, filename=a.filename, params=a.params)
        return message

    async def send(self, **content: Any) -> str:
        """Send from the platform's own address."""
        return await self.deliver(self.build(**content))

    async def deliver(self, message: EmailMessage) -> str:
        try:
            await aiosmtplib.send(
                message,
                hostname=self._s.smtp_host,
                port=self._s.smtp_port,
                username=self._s.smtp_username,
                password=self._s.smtp_password.get_secret_value() if self._s.smtp_password else None,
                start_tls=self._s.smtp_starttls,
                use_tls=self._s.smtp_use_tls,
                timeout=30,
                sender=self._s.bounce_address or None,  # where reports of failed delivery go; None: the From
            )
        except aiosmtplib.SMTPRecipientsRefused as exc:
            if all(r.code >= 500 for r in exc.recipients):
                raise RecipientRefused(str(exc.recipients[0].message)[:300]) from exc
            raise
        return str(message["Message-ID"])
