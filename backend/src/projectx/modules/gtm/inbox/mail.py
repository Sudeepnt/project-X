"""What happens to a new email: support for customers, the shared inbox for everyone else.

Newsletters, receipts and other automated mail never reach this point: they are only kept for searching. Nothing is
answered on its own here; the inbox and support decide that, under the same rules as every other message.
"""

from __future__ import annotations

import html
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.gtm.crm.lifecycle import Cause, find_contact, record_touch, revoke_consent
from projectx.modules.gtm.inbox.service import ingest
from projectx.modules.gtm.models import InboxItem, Message
from projectx.modules.gtm.nurture.sequences import stop_enrollments
from projectx.modules.gtm.sales import Outreach
from projectx.spine.bus import BusContext, on
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.mailbox.bounces import mark_bounced
from projectx.spine.mailbox.models import MailMessage
from projectx.spine.mailbox.parse import plain_subject, strip_quotes, wants_out
from projectx.spine.tenancy.models import Business

CUSTOMER = {"customer", "active", "expansion", "advocate"}


class MailSorted(EventData):
    mail_id: str
    to: str  # support | inbox | opted_out | bounce


register_event("gtm.mail.sorted", "A new email was sorted", MailSorted)


@on("spine.mail.received", "gtm.sort_mail")
async def sort_mail(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        mail = await session.get(MailMessage, uuid.UUID(ctx.data["mail_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if mail is None or business is None:
            return {"skipped": "gone"}
        to = await _bounce(session, business, mail) if mail.kind == "bounce" else await _person(session, business, mail)
        await append(
            session,
            business_id=ctx.business_id,
            type="gtm.mail.sorted",
            actor=Actor.agent("pack:gtm.inbox"),
            subject=("mail", mail.id),
            data={"mail_id": str(mail.id), "to": to},
            **ctx.cause,
        )
        return {"to": to}


@on("spine.mail.bounced", "gtm.stop_after_bounce")
async def stop_after_bounce(ctx: BusContext) -> dict[str, Any]:
    """However the dead address was found (the mailbox, the mail server refusing it, a report to the platform), the
    person's sequences stop."""
    async with ctx.services.db.tenant(ctx.business_id) as session:
        stopped = await stop_enrollments(
            session, ctx.business_id, uuid.UUID(ctx.data["contact_id"]), reason="address bounced"
        )
    return {"stopped": stopped}


async def _bounce(session: AsyncSession, business: Business, mail: MailMessage) -> str:
    """A delivery report. Only addresses we did write to are believed: anyone can send a fake report."""
    written = set(
        (
            await session.execute(
                select(MailMessage.message_id).where(
                    MailMessage.direction == "out", MailMessage.message_id.in_(mail.references or [""])
                )
            )
        ).scalars()
    ) | set(
        (await session.execute(select(Message.provider_id).where(Message.provider_id.in_(mail.references or [""]))))
        .scalars()
        .all()
    )
    if written:
        for contact_id in await mark_bounced(session, business.id, [str(a) for a in mail.to or []]):
            await stop_enrollments(session, business.id, contact_id, reason="address bounced")
    return "bounce"


async def _person(session: AsyncSession, business: Business, mail: MailMessage) -> str:
    contact = await find_contact(session, business.id, email=mail.from_address)
    if contact is not None:
        mail.contact_id = contact.id
        await stop_enrollments(session, business.id, contact.id, reason="they replied")
        for o in (
            await session.execute(select(Outreach).where(Outreach.contact_id == contact.id, Outreach.status == "sent"))
        ).scalars():
            o.status = "answered"
        if wants_out(mail.text):
            await revoke_consent(session, contact, channel="email", source="email_reply", actor=Actor.public())
            return "opted_out"
        await record_touch(
            session,
            business,
            contact,
            kind="dm",
            channel="email",
            data={"mail_id": str(mail.id)},
            cause=Cause("inbox", mail.id),
        )
    if mail.ref_type == "ticket" or (contact is not None and contact.stage in CUSTOMER):
        return "support"
    words = strip_quotes(mail.text)
    item = await ingest(
        session,
        business,
        platform="email",
        kind="email",
        external_id=f"mail:{mail.id}",
        text=f"{mail.subject}\n\n{words}".strip(),
        author_handle=mail.from_address,
        author_name=mail.from_name or None,
        thread_id=str((mail.references or [mail.message_id])[0])[:200],
        received_at=mail.received_at,
        meta={"mail_id": str(mail.id)},
    )
    if item is not None:
        item.contact_id = contact.id if contact else None
        mail.ref_type, mail.ref_id = "inbox_item", item.id
    return "inbox"


async def answer_to(session: AsyncSession, item: InboxItem) -> tuple[str, str]:
    """(address, subject) for an answer. A Reply-To on another domain is ignored: it is a common trick to make
    someone write to a stranger."""
    mail = await session.get(MailMessage, uuid.UUID(str((item.meta or {})["mail_id"])))
    if mail is None:  # the mailbox was disconnected since; the sender's address is still on the item
        return str(item.author_handle), "Re: your message"
    same_domain = mail.reply_to.rsplit("@", 1)[-1] == mail.from_address.rsplit("@", 1)[-1]
    subject = mail.subject if plain_subject(mail.subject) != mail.subject.strip().lower() else f"Re: {mail.subject}"
    return (mail.reply_to if mail.reply_to and same_domain else mail.from_address), subject or "Re: your message"


def as_html(text: str) -> str:
    return "".join(
        f"<p>{html.escape(block).replace(chr(10), '<br>')}</p>" for block in text.strip().split("\n\n") if block.strip()
    )
