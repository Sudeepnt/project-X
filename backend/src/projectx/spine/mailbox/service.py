"""Connecting a mailbox, reading what comes in, sending from it.

Each new mail becomes a `spine.mail.received` event; the departments decide what to do with it (see
`modules/gtm/inbox/mail.py`). Mail that was there before the mailbox was connected is kept for searching only.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotConfigured, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.calendar.sync import ProviderConfig, provider_config, with_expiry
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, RetryLater, job, periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.mailbox import transport as tp
from projectx.spine.mailbox.models import Mailbox, MailMessage
from projectx.spine.mailbox.parse import MAX_TEXT, Parsed, parse
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from projectx.services import Services
    from projectx.settings import Settings

BATCH = 50  # mails read per run
KEEP_AUTOMATED = timedelta(days=90)
SCOPES = {
    "google": (
        "openid",
        "email",
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.send",
    ),
    "microsoft": ("openid", "email", "offline_access", "User.Read", "Mail.Read", "Mail.Send"),
}


class MailboxChanged(EventData):
    mailbox_id: str
    provider: str
    change: str


class MailReceived(EventData):
    mail_id: str
    mailbox_id: str
    kind: str


register_event("spine.mailbox.changed", "A mailbox was connected, lost or removed", MailboxChanged)
register_event("spine.mail.received", "A new email arrived in a connected mailbox", MailReceived)


def private_ok(s: Settings) -> bool:
    return s.allow_private_mail_servers or s.env in ("dev", "test")


def oauth_config(provider: str, s: Settings) -> ProviderConfig:
    """The same Google or Microsoft app as the calendar, asking for mail instead."""
    c = provider_config(provider, s)
    return ProviderConfig(c.authorize_url, c.token_url, SCOPES[provider], c.client_id, c.client_secret, c.extra)


def _token(services: Services, business_id: uuid.UUID, mailbox_id: uuid.UUID, provider: str) -> tp.Token:
    async def token(force: bool) -> str:
        async with services.db.tenant(business_id) as session:
            box = await session.get(Mailbox, mailbox_id, with_for_update=True)  # one refresh at a time
            if box is None:
                raise tp.MailLogin("The mailbox was removed")
            creds = await services.vault.borrow(session, business_id, box.secret_id, purpose="mail", actor="mailbox")
            fresh_enough = datetime.fromisoformat(creds["expires_at"]) > utcnow() + timedelta(minutes=2)
            if fresh_enough and not force:
                return str(creds["access_token"])
            c = oauth_config(provider, services.settings)
            res = await services.http.post(
                c.token_url,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": creds.get("refresh_token") or "",
                    "client_id": c.client_id,
                    "client_secret": c.client_secret,
                },
            )
            if res.status_code in (400, 401):
                raise tp.MailLogin("The sign-in ended")
            if res.status_code >= 400:
                raise tp.MailError(f"Couldn't renew the sign-in ({res.status_code})")
            creds = with_expiry(res.json(), creds)
            await services.vault.update(session, business_id, box.secret_id, creds)
            return str(creds["access_token"])

    return token


async def open_transport(services: Services, session: AsyncSession, box: Mailbox) -> tp.Transport:
    if box.provider == "imap":
        secret = await services.vault.borrow(session, box.business_id, box.secret_id, purpose="mail", actor="mailbox")
        return tp.ImapSmtp({**box.settings, "address": box.address}, secret, private_ok=private_ok(services.settings))
    token = _token(services, box.business_id, box.id, box.provider)
    return (tp.Gmail if box.provider == "google" else tp.Outlook)(services.http, token)


# ---------------------------------------------------------------- connecting


async def connect_imap(
    session: AsyncSession,
    services: Services,
    business_id: uuid.UUID,
    *,
    address: str,
    password: str,
    servers: dict[str, Any],
    user_id: uuid.UUID | None,
) -> Mailbox:
    address = address.strip().lower()
    if not servers.get("imap_host") or not servers.get("smtp_host"):
        guessed = await tp.guess(services.http, address)
        if guessed["provider"] == "microsoft":
            raise ValidationFailed(
                "Microsoft mailboxes no longer accept passwords; sign in with Microsoft instead",
                code="sign_in_with_microsoft",
            )
        servers = {**guessed, **{k: v for k, v in servers.items() if v}}
    settings = {k: v for k, v in servers.items() if k != "provider" and v is not None}
    secret = {"password": password.replace(" ", "") if settings["imap_host"] == "imap.gmail.com" else password}
    trial = tp.ImapSmtp({**settings, "address": address}, secret, private_ok=private_ok(services.settings))
    try:  # before anything is saved
        await trial.try_out()
    except (tp.MailError, tp.MailLogin) as exc:
        hint = ""
        if settings["imap_host"] == "imap.gmail.com":
            hint = " Gmail needs an app password: Google Account, Security, 2-Step Verification, App passwords."
        raise ValidationFailed(f"{exc}.{hint}", code="mailbox_test_failed") from exc
    finally:
        await trial.close()
    return await save(session, services, business_id, "imap", address, secret, settings, user_id)


async def save(
    session: AsyncSession,
    services: Services,
    business_id: uuid.UUID,
    provider: str,
    address: str,
    secret: dict[str, Any],
    settings: dict[str, Any],
    user_id: uuid.UUID | None,
) -> Mailbox:
    address = address.strip().lower()
    box: Mailbox | None = await session.scalar(select(Mailbox).where(Mailbox.address == address).with_for_update())
    if box is None:
        secret_id = await services.vault.put(
            session,
            business_id,
            kind="oauth_token" if provider != "imap" else "api_key",
            label="mailbox",
            secret=secret,
        )
        box = Mailbox(
            business_id=business_id, provider=provider, address=address, secret_id=secret_id, connected_by=user_id
        )
        session.add(box)
        change = "connected"
    else:
        await services.vault.update(session, business_id, box.secret_id, secret)
        if box.provider != provider:
            box.provider, box.cursor = provider, {}
        change = "reconnected"
    box.settings, box.status, box.last_error = settings, "connected", None
    await session.flush()
    await _changed(session, box, change, Actor.user(user_id) if user_id else Actor.system("mailbox"))
    await _queue_sync(session, box, f"{change}:{utcnow():%Y%m%d%H%M%S}")
    return box


async def _changed(session: AsyncSession, box: Mailbox, change: str, actor: Actor) -> None:
    await append(
        session,
        business_id=box.business_id,
        type="spine.mailbox.changed",
        actor=actor,
        subject=("mailbox", box.id),
        data={"mailbox_id": str(box.id), "provider": box.provider, "change": change},
    )


async def remove(session: AsyncSession, services: Services, box: Mailbox, *, actor: Actor) -> None:
    """The password and every stored mail go; what the departments made from them (tickets, replies) stays."""
    await services.vault.delete(session, box.business_id, box.secret_id)
    await _changed(session, box, "removed", actor)
    await session.delete(box)


async def lost(services: Services, business_id: uuid.UUID, mailbox_id: uuid.UUID, reason: str) -> None:
    async with services.db.tenant(business_id) as session:
        box = await session.get(Mailbox, mailbox_id, with_for_update=True)
        if box is None or box.status == "error":
            return
        box.status, box.last_error = "error", reason[:500]
        await _changed(session, box, "lost", Actor.system("mailbox"))
        await notify(
            session,
            business_id,
            kind="mailbox.lost",
            level="warning",
            title=f"Reconnect {box.address}",
            body=f"{reason}. New mail isn't being read, and replies go out from the platform's address until then.",
            link="/settings/mail",
        )


# ---------------------------------------------------------------- reading


async def _queue_sync(session: AsyncSession, box: Mailbox, key: str) -> None:
    await enqueue(
        session,
        "spine.mail.sync",
        {"mailbox_id": str(box.id)},
        business_id=box.business_id,
        idempotency_key=f"mailsync:{box.id}:{key}",
    )


@periodic("spine.mail.schedule", every=timedelta(minutes=3))
async def schedule(services: Services, now: datetime) -> None:
    window = f"{now:%Y%m%d%H}{now.minute // 3:02d}"
    async with services.db.session() as session:
        ids = (await session.execute(select(Business.id).where(Business.status == "active"))).scalars().all()
    for business_id in ids:
        async with services.db.tenant(business_id) as session:
            for box in (await session.execute(select(Mailbox).where(Mailbox.status == "connected"))).scalars():
                await _queue_sync(session, box, window)


@periodic("spine.mail.prune", every=timedelta(hours=24))
async def prune(services: Services, now: datetime) -> None:
    """Newsletters, receipts and notifications are kept for a while for searching, then dropped."""
    from sqlalchemy import delete

    async with services.db.session() as session:
        ids = (await session.execute(select(Business.id))).scalars().all()
    for business_id in ids:
        async with services.db.tenant(business_id) as session:
            await session.execute(
                delete(MailMessage).where(
                    MailMessage.kind == "automated", MailMessage.received_at < now - KEEP_AUTOMATED
                )
            )


@job("spine.mail.sync", max_attempts=4, timeout_s=600, priority=40)
async def sync(ctx: JobContext) -> dict[str, Any] | None:
    business_id = ctx.require_business()
    mailbox_id = uuid.UUID(ctx.payload["mailbox_id"])
    services = ctx.services
    async with services.db.tenant(business_id) as session:
        box = await session.get(Mailbox, mailbox_id)
        if box is None or box.status != "connected":
            return {"skipped": box.status if box else "removed"}
        transport = await open_transport(services, session, box)
        cursor = tp.Cursor.load(box.cursor)
        # Mail from before connecting is never acted on. On the first read that is whatever is older than the
        # connection; later only mail that is clearly older (moved back into the inbox, or a renumbered mailbox), so a
        # mail server whose clock is a little slow can't make new mail look old.
        old_before = box.created_at - (timedelta(days=1) if box.last_synced_at else timedelta(0))
        since = box.last_synced_at - timedelta(days=2) if box.last_synced_at else tp.first_read_from(utcnow())
        own = {a.lower() for a in (await session.execute(select(Mailbox.address))).scalars()}
    read = 0
    try:
        ids = await transport.new(cursor, since, BATCH)
        async with services.db.tenant(business_id) as session:
            rows = await session.execute(
                select(MailMessage.uid).where(MailMessage.mailbox_id == mailbox_id, MailMessage.uid.in_(ids))
            )
            known = set(rows.scalars())
        waiting = [u for u in ids if u not in known]
        for uid in waiting[:BATCH]:
            try:
                data, at = await transport.raw(uid)
            except LookupError:
                continue  # deleted or moved in the meantime
            mail = parse(data)
            cursor = transport.move(cursor, uid, at)
            read += await _store(services, business_id, mailbox_id, uid, mail, at, cursor, own, at < old_before)
    except tp.MailLogin as exc:
        await lost(services, business_id, mailbox_id, str(exc))
        return {"lost": str(exc), "read": read}
    except tp.MailError as exc:
        async with services.db.tenant(business_id) as session:
            box = await session.get(Mailbox, mailbox_id)
            if box is not None:
                box.last_error = str(exc)[:500]
        if ctx.attempt >= 3:
            return {"unreachable": str(exc), "read": read}  # the next round, in a few minutes, tries again
        raise RetryLater(60, str(exc)) from exc
    finally:
        await transport.close()
    async with services.db.tenant(business_id) as session:
        box = await session.get(Mailbox, mailbox_id)
        if box is not None:
            box.last_synced_at, box.last_error = utcnow(), None
            if not box.cursor:  # an empty mailbox: start from now
                box.cursor = tp.Cursor(after=int(utcnow().timestamp()) - 300).dump()
            if len(waiting) > BATCH:
                await _queue_sync(session, box, f"more:{uuid.uuid4().hex[:10]}")
    return {"read": read}


async def _store(
    services: Services,
    business_id: uuid.UUID,
    mailbox_id: uuid.UUID,
    uid: str,
    mail: Parsed,
    at: datetime,
    cursor: tp.Cursor,
    own: set[str],
    history: bool,
) -> int:
    """One mail, its event and the reading position, saved together: a crash can neither lose nor repeat a mail."""
    kind = "own" if mail.from_address in own else mail.kind
    async with services.db.tenant(business_id) as session:
        box = await session.get(Mailbox, mailbox_id, with_for_update=True)
        if box is None:
            return 0
        box.cursor = cursor.dump()
        already = await session.scalar(
            select(MailMessage.id).where(
                MailMessage.mailbox_id == mailbox_id, MailMessage.message_id == mail.message_id[:400]
            )
        )
        if already is not None:  # the server renumbered the mailbox, or it is a copy of something we sent
            return 0
        ref = await _thread_ref(session, mail.references)
        mail_id = await session.scalar(
            insert(MailMessage)
            .values(
                business_id=business_id,
                mailbox_id=mailbox_id,
                uid=uid[:300],
                direction="in",
                kind=kind,
                message_id=mail.message_id[:400],
                references=mail.references,
                from_address=mail.from_address,
                from_name=mail.from_name,
                reply_to=mail.reply_to,
                to=mail.to,
                subject=mail.subject,
                text=mail.text if kind != "bounce" else "",
                attachments=mail.attachments,
                ref_type=ref[0] if ref else None,
                ref_id=ref[1] if ref else None,
                history=history,
                received_at=min(at, utcnow()).astimezone(UTC),
            )
            .on_conflict_do_nothing(index_elements=[MailMessage.mailbox_id, MailMessage.uid])
            .returning(MailMessage.id)
        )
        if mail_id is None:
            return 0
        if kind == "bounce":
            row = await session.get(MailMessage, mail_id)
            assert row is not None
            row.to = mail.bounced  # for a delivery report: the addresses that don't exist
        if not history and kind in ("person", "bounce"):
            await append(
                session,
                business_id=business_id,
                type="spine.mail.received",
                actor=Actor.system("mailbox"),
                subject=("mail", mail_id),
                data={"mail_id": str(mail_id), "mailbox_id": str(mailbox_id), "kind": kind},
            )
    return 1


async def _thread_ref(session: AsyncSession, references: list[str]) -> tuple[str, uuid.UUID] | None:
    """What this mail is an answer to, if the thread contains something we sent or already filed."""
    if not references:
        return None
    row = (
        await session.execute(
            select(MailMessage.ref_type, MailMessage.ref_id)
            .where(MailMessage.message_id.in_(references), MailMessage.ref_id.is_not(None))
            .order_by(MailMessage.received_at.desc())
            .limit(1)
        )
    ).first()
    return (row[0], row[1]) if row and row[0] and row[1] else None


# ---------------------------------------------------------------- sending


async def sending_box(session: AsyncSession) -> Mailbox | None:
    """The mailbox one-to-one mail leaves from: the first one connected that works."""
    box: Mailbox | None = await session.scalar(
        select(Mailbox).where(Mailbox.status == "connected").order_by(Mailbox.created_at).limit(1)
    )
    return box


async def last_from_them(session: AsyncSession, ref: tuple[str, uuid.UUID]) -> MailMessage | None:
    """The newest mail we got about this ticket or conversation: the one an answer goes under."""
    mail: MailMessage | None = await session.scalar(
        select(MailMessage)
        .where(MailMessage.ref_type == ref[0], MailMessage.ref_id == ref[1], MailMessage.direction == "in")
        .order_by(MailMessage.received_at.desc())
        .limit(1)
    )
    return mail


async def send_from(
    services: Services,
    business_id: uuid.UUID,
    mailbox_id: uuid.UUID,
    message: EmailMessage,
    text: str,
    ref: tuple[str, uuid.UUID] | None,
) -> str:
    """Send from the business's own mailbox and keep a copy, so the answer is recognised when it comes."""
    async with services.db.tenant(business_id) as session:
        box = await session.get(Mailbox, mailbox_id)
        if box is None:
            raise NotConfigured("The mailbox was removed")
        transport = await open_transport(services, session, box)
        parent = await last_from_them(session, ref) if ref else None
        if parent is not None and parent.mailbox_id == mailbox_id:
            chain = [*(parent.references or []), parent.message_id]
            message["In-Reply-To"] = parent.message_id
            message["References"] = " ".join(chain[-10:])
    try:
        given = await transport.send(message)
    except tp.MailLogin as exc:
        await lost(services, business_id, mailbox_id, str(exc))
        raise
    finally:
        await transport.close()
    message_id = (given or str(message["Message-ID"])).strip()
    async with services.db.tenant(business_id) as session:
        contact_id = parent.contact_id if parent is not None else None
        session.add(
            MailMessage(
                business_id=business_id,
                mailbox_id=mailbox_id,
                uid=f"sent:{message_id}"[:300],
                direction="out",
                kind="sent",
                message_id=message_id[:400],
                references=[*(parent.references or []), parent.message_id] if parent is not None else [],
                from_address=box.address,
                to=[str(message["To"])[:254]],
                subject=str(message["Subject"])[:500],
                text=text[:MAX_TEXT],
                contact_id=contact_id,
                ref_type=ref[0] if ref else None,
                ref_id=ref[1] if ref else None,
                received_at=utcnow(),
            )
        )
    return message_id


# ---------------------------------------------------------------- views and search


def mailbox_view(b: Mailbox) -> dict[str, Any]:
    return {
        "id": str(b.id),
        "provider": b.provider,
        "address": b.address,
        "status": b.status,
        "servers": {k: b.settings.get(k) for k in ("imap_host", "smtp_host", "smtp_port") if b.settings.get(k)},
        "last_synced_at": b.last_synced_at.isoformat() if b.last_synced_at else None,
        "last_error": b.last_error,
    }


def mail_view(m: MailMessage, *, full: bool = False) -> dict[str, Any]:
    out = {
        "id": str(m.id),
        "direction": m.direction,
        "kind": m.kind,
        "from": {"address": m.from_address, "name": m.from_name},
        "to": m.to,
        "subject": m.subject,
        "snippet": " ".join(m.text.split())[:200],
        "attachments": m.attachments,
        "contact_id": str(m.contact_id) if m.contact_id else None,
        "ref": {"type": m.ref_type, "id": str(m.ref_id)} if m.ref_id else None,
        "received_at": m.received_at.isoformat(),
    }
    return {**out, "text": m.text} if full else out


async def search(
    session: AsyncSession,
    query: str | None,
    *,
    kind: str | None = None,
    limit: int = 50,
    before: tuple[datetime, uuid.UUID] | None = None,
) -> list[MailMessage]:
    """Best match first with a `query`, otherwise the newest first. `before` continues the newest-first list."""
    stmt = select(MailMessage)
    if query and query.strip():
        wanted = func.websearch_to_tsquery("simple", query.strip()[:200])
        stmt = stmt.where(MailMessage.search.op("@@")(wanted)).order_by(
            func.ts_rank(MailMessage.search, wanted).desc(), MailMessage.received_at.desc()
        )
    else:
        stmt = stmt.order_by(MailMessage.received_at.desc(), MailMessage.id.desc())
        if before:
            ts, last_id = before
            stmt = stmt.where(
                or_(MailMessage.received_at < ts, (MailMessage.received_at == ts) & (MailMessage.id < last_id))
            )
    if kind:
        stmt = stmt.where(MailMessage.kind == kind)
    return list((await session.execute(stmt.limit(max(1, min(limit, 201))))).scalars())
