"""Delivery reports for mail that left from the platform's own address.

A business without a connected mailbox or its own mail server sends from the platform's address. When such a mail
can't be delivered, the report goes back to the platform, not to the business's mailbox, so nothing used to learn
that the address was dead. Now each such mail is noted: its Message-ID, the business and a keyed hash of the address
(no address is kept; `spine.prune` drops notes after 30 days). Every few minutes the platform's bounce mailbox is
read. A report counts only when it is about a mail we sent to that very address: anyone can send a fake report.

Mail providers that return delivery reports by mail (or send them on as mail) work with this. Those that report
bounces only through their own webhook (Resend, Postmark, SendGrid, Mailgun) are in `bounce_webhooks.py`.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, func, select
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base
from projectx.kernel import keys
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.jobs.registry import periodic
from projectx.spine.mailbox.bounces import mark_bounced
from projectx.spine.mailbox.parse import parse
from projectx.spine.mailbox.transport import Cursor, ImapSmtp, MailError, MailLogin

READ_AT_ONCE = 200
CURSOR = "platform_bounces"


class PlatformMail(Base):
    """A mail that left from the platform's address for a business: enough to believe a report about it."""

    __tablename__ = "platform_mail_sent"
    __table_args__ = (Index("ix_platform_mail_sent_to_hash_sent_at", "to_hash", "sent_at"),)  # webhook reports

    message_id: Mapped[str] = mapped_column(String(400), primary_key=True)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    to_hash: Mapped[str] = mapped_column(String(64))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class PlatformCursor(Base):
    """Where the platform got to in reading one of its own mailboxes."""

    __tablename__ = "platform_cursors"

    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def address_hash(services: Services, address: str) -> str:
    """Keyed, so a list of hashes can't be matched against a list of addresses without the platform's secret."""
    key = keys.lasting(services.settings, "mail-address").encode()
    return hmac.new(key, address.strip().lower().encode(), hashlib.sha256).hexdigest()


async def note_sent(services: Services, business_id: uuid.UUID, message_id: str, to: str) -> None:
    async with services.db.session() as session:
        await session.execute(
            insert(PlatformMail)
            .values(message_id=message_id[:400], business_id=business_id, to_hash=address_hash(services, to))
            .on_conflict_do_nothing(index_elements=[PlatformMail.message_id])
        )


def mailbox(services: Services) -> ImapSmtp | None:
    """The mailbox delivery reports arrive in, when the install has one."""
    s = services.settings
    if not (s.bounce_imap_host and s.bounce_imap_username and s.bounce_imap_password):
        return None
    host = s.bounce_imap_host.strip().lower()
    settings = {
        "imap_host": host,
        "imap_port": s.bounce_imap_port,
        "username": s.bounce_imap_username,
        "address": s.bounce_imap_username,
        "plain": host in ("127.0.0.1", "localhost", "::1"),  # a relay on this machine only
    }
    # The install's own setting, not a customer's: its own network may be where the mailbox is.
    return ImapSmtp(settings, {"password": s.bounce_imap_password.get_secret_value()}, private_ok=True)


async def believe(services: Services, references: list[str], bounced: list[str]) -> dict[uuid.UUID, list[str]]:
    """The addresses a report shows dead, by business, where it is about a mail we sent to that address."""
    if not references or not bounced:
        return {}
    async with services.db.session() as session:
        sent = (await session.execute(select(PlatformMail).where(PlatformMail.message_id.in_(references)))).scalars()
        found: dict[uuid.UUID, list[str]] = {}
        for row in sent:
            for address in bounced:
                if hmac.compare_digest(row.to_hash, address_hash(services, address)):
                    found.setdefault(row.business_id, []).append(address)
    return found


@periodic("spine.mail.platform_bounces", every=timedelta(minutes=10))
async def every_few_minutes(services: Services, now: datetime) -> None:
    await read_reports(services, now)


async def read_reports(services: Services, now: datetime) -> dict[str, int]:
    """Read new mail in the bounce mailbox; returns how many were read and how many addresses marked dead."""
    box = mailbox(services)
    if box is None:
        return {"read": 0, "marked": 0}
    async with services.db.session() as session:
        row = await session.get(PlatformCursor, CURSOR)
        cursor = Cursor.load(row.data if row else {})
    marked = read = 0
    try:
        for uid in await box.new(cursor, now - timedelta(days=7), READ_AT_ONCE):
            try:
                raw, at = await box.raw(uid)
            except LookupError:  # removed while we were reading
                cursor = box.move(cursor, uid, now)
                continue
            mail = parse(raw)
            read += 1
            if mail.kind == "bounce":
                for business_id, addresses in (await believe(services, mail.references, mail.bounced)).items():
                    async with services.db.tenant(business_id) as session:
                        marked += len(await mark_bounced(session, business_id, addresses))
            cursor = box.move(cursor, uid, at)
    except (MailError, MailLogin):
        pass  # the next run tries again from where this one got to
    finally:
        await box.close()
        async with services.db.session() as session:
            await session.execute(
                insert(PlatformCursor)
                .values(name=CURSOR, data=cursor.dump(), updated_at=utcnow())
                .on_conflict_do_update(
                    index_elements=[PlatformCursor.name], set_={"data": cursor.dump(), "updated_at": utcnow()}
                )
            )
    return {"read": read, "marked": marked}
