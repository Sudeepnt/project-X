"""The one way a business's email leaves the platform.

A business that set up its own mail server sends everything through it, from its own address. Everyone else
sends through the platform's. Nothing that mails on a business's behalf should call `services.mailer` directly.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from email.utils import formataddr, parseaddr
from typing import TYPE_CHECKING, Any

from projectx.spine.integrations.service import mail_server

if TYPE_CHECKING:
    from projectx.services import Services


@dataclass(frozen=True)
class Sender:
    """Resolved once, then reused: a batch shouldn't read the vault for every message."""

    services: Services
    server: dict[str, Any] | None  # the business's own SMTP settings, or None for the platform's
    business_id: uuid.UUID | None = None

    @property
    def address(self) -> str:
        """The address mail actually leaves from (also what a calendar invitation names as organiser)."""
        own = (self.server or {}).get("from_address")
        return parseaddr(own or self.services.settings.email_from)[1]

    async def send(self, *, from_name: str | None = None, agent_for: str | None = None, **message: Any) -> str:
        """`from_name` is who the mail is from when the business's own settings don't already name someone.
        `agent_for` is the business name when an agent wrote the message: it is labelled as coming from an AI.
        The address is never the caller's choice: a server only accepts its own."""
        from projectx.spine import ai_label
        from projectx.spine.practice import maybe_fail

        if agent_for:  # written by an agent: say so (the business name is who it works for)
            message["html"], message["text"] = ai_label.email(agent_for, message.get("html") or "", message["text"])
            message["headers"] = {**ai_label.HEADER, **(message.get("headers") or {})}

        await maybe_fail(self.services.db, self.business_id, "mail server")  # practice companies only
        name = " ".join((from_name or "").split())  # no line breaks in a header
        if self.server:
            own_name = parseaddr(self.server.get("from_address") or "")[0]
            message["from_addr"] = formataddr((own_name or name, self.address))
            message["server"] = self.server
        elif name:
            message["from_addr"] = formataddr((name, self.address))
        return await self.services.mailer.send(**message)


async def sender_for(services: Services, business_id: uuid.UUID | None) -> Sender:
    return Sender(services, await mail_server(services, business_id), business_id)
