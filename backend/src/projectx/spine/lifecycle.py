"""The rhythm of a business on the platform.

Agents wake on events, not timers (blueprint cost rule 3). The one exception is the daily cycle:
once a day per business, in its own morning, each module checks pace, plans the next day and
prepares the founder's briefing (cost rule 4). The weekly cycle runs the review and the
learning updates. Both are enqueued with idempotency keys, so they run once per period even
if several schedulers ever overlapped.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import select

from projectx.kernel.time import utcnow, zone
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, PermanentFailure, job, periodic
from projectx.spine.modules import modules
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from projectx.services import Services

log = structlog.get_logger("lifecycle")


@periodic("spine.schedule_cycles", every=timedelta(minutes=15))
async def schedule_cycles(services: Services, now: datetime) -> None:
    hour = services.settings.daily_cycle_hour_local
    async with services.db.session() as session:
        rows = (await session.execute(select(Business.id, Business.timezone).where(Business.status == "active"))).all()
        for business_id, tz in rows:
            local = now.astimezone(zone(tz))
            if local.hour < hour:
                continue
            day = local.date().isoformat()
            await enqueue(
                session,
                "spine.daily_cycle",
                {"day": day},
                business_id=business_id,
                idempotency_key=f"daily:{business_id}:{day}",
            )
            if local.weekday() == 0:  # Monday morning review
                week = f"{local.isocalendar().year}-W{local.isocalendar().week:02d}"
                await enqueue(
                    session,
                    "spine.weekly_cycle",
                    {"week": week},
                    business_id=business_id,
                    idempotency_key=f"weekly:{business_id}:{week}",
                )


@job("spine.daily_cycle", max_attempts=4, timeout_s=1800, priority=60)
async def daily_cycle(ctx: JobContext) -> dict[str, Any] | None:
    business_id = ctx.require_business()
    ran: list[str] = []
    from projectx.spine.incidents import sweep
    from projectx.spine.packs.registry import ship_versions

    async with ctx.services.db.tenant(business_id) as session:
        await ship_versions(session, business_id)  # a new pack version drops its actions one level
        await sweep(session, business_id, utcnow())  # mistakes in the records go into the incident register
    await _check_record(ctx.services, business_id, from_start=False)
    for module in modules():
        if module.daily_cycle is None:
            continue
        try:
            await module.daily_cycle(ctx.services, business_id)
            ran.append(module.key)
        except Exception:
            ctx.log.exception("daily_cycle.module_failed", module=module.key)
            raise
    from projectx.spine.retention import prune_business
    from projectx.spine.toolbox.service import clear_old

    await clear_old(ctx.services, business_id)  # files the built-in tools made more than a week ago
    return {"modules": ran, "day": ctx.payload.get("day"), "cleared": await prune_business(ctx.services, business_id)}


async def _check_record(services: Services, business_id: uuid.UUID, *, from_start: bool) -> None:
    """The permanent record still adds up; if not, our own staff hear of it (spine/platform_health.py)."""
    from projectx.spine.ledger.service import verify_chain
    from projectx.spine.platform_health import record_chain

    async with services.db.tenant(business_id) as session:
        report = await verify_chain(session, business_id, from_start=from_start)
    await record_chain(services, business_id, report.problem)


@job("spine.weekly_cycle", max_attempts=4, timeout_s=3600, priority=70)
async def weekly_cycle(ctx: JobContext) -> dict[str, Any] | None:
    business_id = ctx.require_business()
    ran: list[str] = []
    from projectx.spine.packs.registry import ship_versions

    async with ctx.services.db.tenant(business_id) as session:
        await ship_versions(session, business_id)  # a new pack version drops its actions one level
    await _check_record(ctx.services, business_id, from_start=True)
    for module in modules():
        if module.weekly_cycle is not None:
            await module.weekly_cycle(ctx.services, business_id)
            ran.append(module.key)
    from projectx.spine.billing.plans import entitlements
    from projectx.spine.brain.review import hold
    from projectx.spine.incidents import sweep

    async with ctx.services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is not None:
            await sweep(session, business_id, utcnow())
            await hold(session, business_id, float(entitlements(business).price_usd_month), utcnow())
    return {"modules": ran, "week": ctx.payload.get("week")}


@job("spine.send_email", max_attempts=8, timeout_s=60, priority=10)
async def send_email(ctx: JobContext) -> dict[str, Any] | None:
    from sqlalchemy import text

    from projectx.spine.integrations.mailing import sender_for
    from projectx.spine.mail import Attachment, RecipientRefused
    from projectx.spine.mailbox.bounces import mark_bounced

    p = ctx.payload
    name: str | None = None
    if ctx.business_id:
        async with ctx.services.db.tenant(ctx.business_id) as session:
            business = await session.get(Business, ctx.business_id)
            if business is not None:
                name = business.name
                p = {**p, "reply_to": p.get("reply_to") or (business.settings or {}).get("reply_to_email")}
    sender = await sender_for(ctx.services, ctx.business_id, personal=True)
    ref = (str(p["ref"][0]), uuid.UUID(p["ref"][1])) if p.get("ref") else None
    files = [Attachment(name, mime, (await ctx.services.blobs.get(key))[0]) for name, mime, key in p.get("files") or []]
    extra: dict[str, Any] = {"attachments": files} if files else {}
    try:
        message_id = await sender.send(
            from_name=name,
            to=p["to"],
            subject=p["subject"],
            html=p["html"],
            text=p["text"],
            reply_to=p.get("reply_to"),
            headers=p.get("headers"),
            ref=ref,
            **extra,
        )
    except RecipientRefused as exc:
        if ctx.business_id:
            async with ctx.services.db.tenant(ctx.business_id) as session:
                await mark_bounced(session, ctx.business_id, [p["to"]])
        raise PermanentFailure(f"the address refused the mail: {exc}") from exc
    # The payload held an address and possibly a one-time link: drop it once delivered.
    async with ctx.services.db.session() as session:
        await session.execute(text("UPDATE jobs SET payload = '{}'::jsonb WHERE id = :id"), {"id": ctx.job_id})
    return {"message_id": message_id}


async def queue_email(
    session: Any,
    *,
    to: str,
    subject: str,
    html: str,
    text: str,
    business_id: uuid.UUID | None = None,
    reply_to: str | None = None,
    headers: dict[str, str] | None = None,
    agent: bool = False,
    ref: tuple[str, uuid.UUID] | None = None,
    files: list[tuple[str, str, str]] | None = None,
) -> None:
    """`agent=True` for anything an agent wrote to a person: it is labelled as coming from an AI (spine/ai_label.py).
    `ref` is the ticket or conversation the mail belongs to, so it joins that thread and the answer finds it.
    `files` are attachments already in the blob store, as (file name, type, key): the job carries keys, not bytes."""
    if agent:
        from projectx.spine import ai_label
        from projectx.spine.tenancy.models import Business

        business = await session.get(Business, business_id) if business_id else None
        html, text = ai_label.email(business.name if business else "this business", html, text)
        headers = {**ai_label.HEADER, **(headers or {})}
    await enqueue(
        session,
        "spine.send_email",
        {
            "to": to,
            "subject": subject,
            "html": html,
            "text": text,
            "reply_to": reply_to,
            "headers": headers or {},
            "ref": [ref[0], str(ref[1])] if ref else None,
            "files": [list(f) for f in files or []],
        },
        business_id=business_id,
    )


@periodic("spine.prune", every=timedelta(hours=6))
async def prune(services: Services, now: datetime) -> None:
    """Housekeeping so tables don't grow forever. What goes, and when, is the list in spine/retention.py."""
    from projectx.spine.retention import prune_platform

    await prune_platform(services)
