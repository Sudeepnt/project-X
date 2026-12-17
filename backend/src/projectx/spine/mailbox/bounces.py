"""Addresses that don't exist. Mailing them again harms the sender's reputation, so every department stops at once."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.twin.models import Contact


class AddressBounced(EventData):
    contact_id: str


register_event("spine.mail.bounced", "A contact's email address doesn't exist", AddressBounced)


async def mark_bounced(session: AsyncSession, business_id: uuid.UUID, addresses: list[str]) -> list[uuid.UUID]:
    wanted = [a.strip().lower() for a in addresses if a]
    rows = (
        await session.execute(select(Contact).where(Contact.email.in_(wanted), Contact.email_status != "bounced"))
    ).scalars()
    marked = []
    for contact in rows:
        contact.email_status = "bounced"
        marked.append(contact.id)
        await append(
            session,
            business_id=business_id,
            type="spine.mail.bounced",
            actor=Actor.system("mailbox"),
            subject=("contact", contact.id),
            data={"contact_id": str(contact.id)},
        )
    return marked
