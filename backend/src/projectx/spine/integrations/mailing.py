"""The one way a business's email leaves the platform.

- One-to-one mail (replies, invoices, invitations, first messages) goes from the business's connected mailbox, so it
  comes from their own address, sits in their Sent folder, and the answer comes back to us in the same thread.
- Newsletters and sequences go through their own mail server if they set one up: ordinary mailboxes limit how many
  mails leave in a day.
- Without either, mail leaves from the platform's address with the business's name, and answers go to its mailbox.

Nothing that mails on a business's behalf should call `services.mailer` directly.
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
    mailbox: tuple[uuid.UUID, str] | None = None  # the connected mailbox (id, address), for one-to-one mail
    answers_to: str | None = None  # where replies go when nothing else is said

    @property
    def address(self) -> str:
        """The address mail actually leaves from (also what a calendar invitation names as organiser)."""
        if self.mailbox:
            return self.mailbox[1]
        own = (self.server or {}).get("from_address")
        return parseaddr(own or self.services.settings.email_from)[1]

    async def send(
        self,
        *,
        from_name: str | None = None,
        agent_for: str | None = None,
        ref: tuple[str, uuid.UUID] | None = None,
        **message: Any,
    ) -> str:
        """`from_name` is who the mail is from when the business's own settings don't already name someone.
        `agent_for` is the business name when an agent wrote the message: it is labelled as coming from an AI.
        `ref` is what the mail is about (a ticket, an inbox item): the answer is filed under it, and the mail itself
        goes under the last one received about it.
        The address is never the caller's choice: a server only accepts its own."""
        from projectx.spine import ai_label
        from projectx.spine.practice import maybe_fail

        if agent_for:  # written by an agent: say so (the business name is who it works for)
            message["html"], message["text"] = ai_label.email(agent_for, message.get("html") or "", message["text"])
            message["headers"] = {**ai_label.HEADER, **(message.get("headers") or {})}

        await maybe_fail(self.services.db, self.business_id, "mail server")  # practice companies only
        name = " ".join((from_name or "").split())  # no line breaks in a header
        if not message.get("reply_to") and self.answers_to and self.answers_to != self.address:
            message["reply_to"] = self.answers_to
        if self.mailbox and self.business_id:
            from projectx.spine.mailbox.service import send_from

            mail = self.services.mailer.build(**message, from_addr=formataddr((name, self.address)))
            return await send_from(self.services, self.business_id, self.mailbox[0], mail, message["text"], ref)
        if self.server:
            from projectx.spine.mailbox.service import private_ok
            from projectx.spine.mailbox.transport import deliver, smtp_client

            own_name = parseaddr(self.server.get("from_address") or "")[0]
            mail = self.services.mailer.build(**message, from_addr=formataddr((own_name or name, self.address)))
            port = int(self.server.get("port") or 587)
            client = await smtp_client(
                str(self.server["host"]),
                port,
                starttls=wants_tls(self.server.get("starttls")),
                private_ok=private_ok(self.services.settings),
            )
            await deliver(client, mail, self.server.get("username") or None, self.server.get("password"))
            return str(mail["Message-ID"])
        if name:
            message["from_addr"] = formataddr((name, self.address))
        message_id = await self.services.mailer.send(**message)
        if self.business_id:  # a report that it bounced comes back to the platform: note whose mail it was
            from projectx.spine.mailbox.platform_bounces import note_sent

            await note_sent(self.services, self.business_id, message_id, str(message["to"]))
        return message_id


def wants_tls(value: Any) -> bool:
    return str(True if value is None else value).lower() not in ("false", "0", "no")


async def sender_for(services: Services, business_id: uuid.UUID | None, *, personal: bool = False) -> Sender:
    """`personal=True` for one-to-one mail: it leaves from the business's connected mailbox when there is one."""
    if business_id is None:
        return Sender(services, None)
    from projectx.spine.mailbox.service import sending_box

    async with services.db.tenant(business_id) as session:
        box = await sending_box(session)
        found = (box.id, box.address) if box is not None else None
    server = await mail_server(services, business_id)
    return Sender(
        services,
        server,
        business_id,
        mailbox=found if personal else None,
        answers_to=found[1] if found else None,
    )
