"""Product and tech packs (blueprint §6: "monitoring and bug fixing; analytics"; graded by uptime, days from request
to release, defects).

- Monitoring. Each business lists addresses to watch (its site, its app, its API). Every few minutes each is fetched
  through the public-only fetcher. Two failures in a row mark it down, open an incident and tell the founder; the
  first success after that marks it back up with the minutes it was down. Uptime is the share of good checks.
- Bug fixing. Every open bug on the roadmap gets a severity and a fix-by date (critical 1 day, high 3, normal 14,
  low 60). Overdue bugs are flagged; shipping one in a release records how many days it took.
- Analytics. The product sends events (sign-up, key action) to a per-business ingest key; user ids are hashed on
  arrival so no personal data is kept. Weekly: active users (day, week, month), the activation funnel the business
  defines, and four-week retention by sign-up week, all computed in code.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, Index, Integer, String, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel import keys
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import today_in, utcnow
from projectx.modules.product.models import Item
from projectx.services import Services
from projectx.spine.bus import BusContext, on
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job, periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.routing.models import RoutingKey
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("product")
FIX_DAYS = {"critical": 1, "high": 3, "normal": 14, "low": 60}
OPEN = ("idea", "planned", "building")  # what is still to do; anything else is finished or dropped
DOWN_AFTER = 2
KEEP_CHECKS = timedelta(days=35)  # the share of good checks looks back 30 days


class Monitor(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "product_monitors"

    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(500))
    every_minutes: Mapped[int] = mapped_column(Integer, default=5)
    expect_text: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="unknown")  # unknown | up | down
    failures: Mapped[int] = mapped_column(Integer, default=0)
    last_checked_at: Mapped[datetime | None]
    down_since: Mapped[datetime | None]
    active: Mapped[bool] = mapped_column(default=True)


class MonitorCheck(IdMixin, TenantMixin, Base):
    """One look at one address. Short-lived: dropped after `KEEP_CHECKS`."""

    __tablename__ = "product_monitor_checks"
    __table_args__ = (Index("ix_product_checks", "business_id", "monitor_id", "checked_at"),)

    monitor_id: Mapped[uuid.UUID]
    checked_at: Mapped[datetime]
    ok: Mapped[bool]
    status_code: Mapped[int | None] = mapped_column(Integer)
    ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(300))


class BugInfo(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "product_bugs"
    __table_args__ = (Index("uq_product_bug_item", "business_id", "item_id", unique=True),)

    item_id: Mapped[uuid.UUID]
    severity: Mapped[str] = mapped_column(String(10), default="normal")
    fix_by: Mapped[date] = mapped_column(Date)
    flagged_at: Mapped[datetime | None]
    fixed_at: Mapped[datetime | None]
    days_to_fix: Mapped[int | None] = mapped_column(Integer)


class ProductEvent(IdMixin, TenantMixin, Base):
    __tablename__ = "product_events"
    __table_args__ = (
        Index("ix_product_events_day", "business_id", "day", "name"),
        Index("ix_product_events_user", "business_id", "user_hash"),
    )

    name: Mapped[str] = mapped_column(String(80))
    user_hash: Mapped[str] = mapped_column(String(32))
    day: Mapped[date] = mapped_column(Date)
    occurred_at: Mapped[datetime]
    props: Mapped[dict[str, Any]] = mapped_column(default=dict)


class AnalyticsSnapshot(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "product_analytics"
    __table_args__ = (Index("uq_product_analytics_week", "business_id", "week", unique=True),)

    week: Mapped[date] = mapped_column(Date)
    body: Mapped[dict[str, Any]] = mapped_column(default=dict)


class MonitorEvent(EventData):
    monitor_id: str
    status: str
    down_minutes: int | None = None


class BugEvent(EventData):
    item_id: str
    severity: str
    days_to_fix: int | None = None


class AnalyticsEvent(EventData):
    week: str
    weekly_active: int


register_event("product.monitor.down", "A watched address stopped answering", MonitorEvent)
register_event("product.monitor.recovered", "A watched address is answering again", MonitorEvent)
register_event("product.bug.overdue", "A bug passed its fix-by date", BugEvent)
register_event("product.bug.fixed", "A bug was fixed in a release", BugEvent)
register_event("product.analytics.snapshot", "The week's product numbers were computed", AnalyticsEvent)


# ---------------------------------------------------------------- monitoring

Probe = Callable[[str, str | None], Awaitable[tuple[bool, int | None, int, str | None]]]


async def http_probe(url: str, expect: str | None) -> tuple[bool, int | None, int, str | None]:
    from projectx.spine.safe_fetch import fetch_public

    started = time.monotonic()
    try:
        res = await fetch_public(url, timeout_s=10.0, user_agent="ProjectX-Monitor/0.1")
    except Exception as exc:
        return False, None, int((time.monotonic() - started) * 1000), _why(exc)
    ms = int((time.monotonic() - started) * 1000)
    ok = 200 <= res.status < 400 and (not expect or expect in res.text)
    return ok, res.status, ms, None if ok else ("expected text missing" if res.status < 400 else f"HTTP {res.status}")


def _why(exc: Exception) -> str:
    """Why an address could not be read, in words the founder can act on (never the library's own message)."""
    if isinstance(exc, ValidationFailed):
        return str(exc)[:300]
    if "certificate" in str(exc).lower():
        return "its security certificate is not valid"
    if "timeout" in type(exc).__name__.lower():
        return "it took too long to answer"
    return "it did not answer"


PROBE: Probe = http_probe  # tests swap this


async def note_check(
    session: AsyncSession,
    business_id: uuid.UUID,
    m: Monitor,
    now: datetime,
    answer: tuple[bool, int | None, int, str | None],
) -> None:
    from projectx.spine.incidents import record
    from projectx.spine.notifications.service import notify

    ok, code, ms, error = answer
    session.add(
        MonitorCheck(
            business_id=business_id, monitor_id=m.id, checked_at=now, ok=ok, status_code=code, ms=ms, error=error
        )
    )
    if ok:
        if m.status == "down" and m.down_since is not None:
            minutes = int((now - m.down_since).total_seconds() // 60)
            await append(
                session,
                business_id=business_id,
                type="product.monitor.recovered",
                actor=AGENT,
                subject=("monitor", m.id),
                data={"monitor_id": str(m.id), "status": "up", "down_minutes": minutes},
            )
            await notify(
                session,
                business_id,
                kind="product.monitor_up",
                title=f"{m.name} is back up after {minutes} min",
                link="/product/monitors",
            )
        m.status, m.failures, m.down_since = "up", 0, None
        return
    m.failures += 1
    if m.failures >= DOWN_AFTER and m.status != "down":
        m.status, m.down_since = "down", now
        await append(
            session,
            business_id=business_id,
            type="product.monitor.down",
            actor=AGENT,
            subject=("monitor", m.id),
            data={"monitor_id": str(m.id), "status": "down"},
        )
        await record(
            session,
            business_id,
            kind="outage",
            module="product",
            title=f"{m.name} is down ({error or 'no answer'})"[:300],
            severity=0.8,
            source=("monitor_outage", f"{m.id}:{now.isoformat()}"),
            occurred_at=now,
        )
        await notify(
            session,
            business_id,
            kind="product.monitor_down",
            level="warning",
            title=f"{m.name} is down",
            body=error or "",
            link="/product/monitors",
        )


def is_due(last: datetime | None, every_minutes: int, now: datetime) -> bool:
    """Half a minute of slack, so a check that starts a few seconds early is not put off by a whole round."""
    return last is None or now - last >= timedelta(minutes=every_minutes) - timedelta(seconds=30)


async def check_due(services: Services, business_id: uuid.UUID, now: datetime) -> int:
    """Look at every address whose turn it is. Claimed first and written after, so no database connection (and no
    lock) is held while a slow site makes up its mind."""
    async with services.db.tenant(business_id) as session:
        monitors = (
            await session.execute(select(Monitor).where(Monitor.active.is_(True)).with_for_update(skip_locked=True))
        ).scalars()
        todo = []
        for m in monitors:
            if is_due(m.last_checked_at, m.every_minutes, now):
                m.last_checked_at = now
                todo.append((m.id, m.url, m.expect_text))
    if not todo:
        return 0
    slots = asyncio.Semaphore(5)

    async def look(url: str, expect: str | None) -> tuple[bool, int | None, int, str | None]:
        async with slots:
            return await PROBE(url, expect)

    answers = await asyncio.gather(*(look(url, expect) for _, url, expect in todo))
    async with services.db.tenant(business_id) as session:
        for (monitor_id, _, _), answer in zip(todo, answers, strict=True):
            found = await session.get(Monitor, monitor_id, with_for_update=True)
            if found is not None and found.active:  # it may have been stopped while we looked
                await note_check(session, business_id, found, now, answer)
    return len(todo)


@job("product.check_monitors", max_attempts=2, timeout_s=300, priority=60)
async def check_job(ctx: JobContext) -> dict[str, Any]:
    return {"checked": await check_due(ctx.services, ctx.require_business(), utcnow())}


@periodic("product.watch_monitors", every=timedelta(minutes=1))
async def watch(services: Services, now: Any) -> None:
    """Addresses are kept per business, so they can only be read inside each one: ask every active business
    whether anything is due, and queue one small job where it is."""
    async with services.db.session() as session:
        bids = list((await session.execute(select(Business.id).where(Business.status == "active"))).scalars())
    for bid in bids:
        async with services.db.tenant(bid) as session:
            rows = await session.execute(
                select(Monitor.last_checked_at, Monitor.every_minutes).where(Monitor.active.is_(True))
            )
            if any(is_due(last, every, now) for last, every in rows.all()):
                await enqueue(
                    session,
                    "product.check_monitors",
                    business_id=bid,
                    idempotency_key=f"monitors:{bid}:{now:%Y%m%d%H%M}",
                )


async def monitors_view(session: AsyncSession) -> list[dict[str, Any]]:
    """The addresses being watched now (stopped ones are left out), with what the last look found."""
    rows = list(
        (await session.execute(select(Monitor).where(Monitor.active.is_(True)).order_by(Monitor.name))).scalars()
    )
    last = {
        c.monitor_id: c
        for c in (
            await session.execute(
                select(MonitorCheck)
                .where(MonitorCheck.monitor_id.in_([m.id for m in rows]))
                .distinct(MonitorCheck.monitor_id)
                .order_by(MonitorCheck.monitor_id, MonitorCheck.checked_at.desc())
            )
        ).scalars()
    }
    return [
        {
            "id": str(m.id),
            "name": m.name,
            "url": m.url,
            "status": m.status,
            "down_since": m.down_since.isoformat() if m.down_since else None,
            "uptime_30d": await uptime(session, m.id),
            "every_minutes": m.every_minutes,
            "expect_text": m.expect_text,
            "last_checked_at": last[m.id].checked_at.isoformat() if m.id in last else None,
            "last_error": last[m.id].error if m.id in last else None,
        }
        for m in rows
    ]


async def uptime(session: AsyncSession, monitor_id: uuid.UUID, days: int = 30) -> float | None:
    since = utcnow() - timedelta(days=days)
    total, good = (
        await session.execute(
            select(func.count(), func.count().filter(MonitorCheck.ok.is_(True))).where(
                MonitorCheck.monitor_id == monitor_id, MonitorCheck.checked_at >= since
            )
        )
    ).one()
    return round(good / total * 100, 3) if total else None


# ---------------------------------------------------------------- bugs


def severity_for(item: Item) -> str:
    text = f"{item.title} {item.description}".lower()
    if any(w in text for w in ("data loss", "security", "can't log in", "cannot log in", "payment fail", "outage")):
        return "critical"
    if item.requesters >= 5 or any(w in text for w in ("crash", "broken", "error")):
        return "high"
    return "normal"


async def triage_bugs(session: AsyncSession, business: Business, today: date) -> dict[str, int]:
    out = {"new": 0, "overdue": 0}
    bugs = (await session.execute(select(Item).where(Item.kind == "bug", Item.status.in_(OPEN)))).scalars()
    for item in bugs:
        info = await session.scalar(select(BugInfo).where(BugInfo.item_id == item.id).with_for_update())
        if info is None:
            sev = severity_for(item)
            # Two people can open the list at the same moment: the second one takes what the first one wrote.
            made = await session.scalar(
                insert(BugInfo)
                .values(
                    id=uuid.uuid4(),
                    business_id=business.id,
                    item_id=item.id,
                    severity=sev,
                    fix_by=item.created_at.date() + timedelta(days=FIX_DAYS[sev]),
                )
                .on_conflict_do_nothing(index_elements=["business_id", "item_id"])
                .returning(BugInfo.id)
            )
            info = await session.scalar(select(BugInfo).where(BugInfo.item_id == item.id).with_for_update())
            assert info is not None
            out["new"] += made is not None
        if info.fix_by < today and info.flagged_at is None:
            info.flagged_at = utcnow()
            await append(
                session,
                business_id=business.id,
                type="product.bug.overdue",
                actor=AGENT,
                subject=("product_item", item.id),
                data={"item_id": str(item.id), "severity": info.severity},
            )
            out["overdue"] += 1
    return out


async def set_severity(session: AsyncSession, item_id: uuid.UUID, severity: str) -> BugInfo:
    if severity not in FIX_DAYS:
        raise ValidationFailed("Severity is critical, high, normal or low")
    item = await session.get(Item, item_id)
    if item is None or item.kind != "bug":
        raise NotFound("Bug not found")
    info = await session.scalar(select(BugInfo).where(BugInfo.item_id == item_id).with_for_update())
    if info is None:
        info = BugInfo(business_id=item.business_id, item_id=item_id, severity=severity, fix_by=date.today())
        session.add(info)
    info.severity = severity
    info.fix_by = item.created_at.date() + timedelta(days=FIX_DAYS[severity])
    info.flagged_at = None
    await session.flush()
    return info


@on("product.item.shipped", "product.bug_fixed")
async def on_shipped(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        item = await session.get(Item, uuid.UUID(ctx.data["item_id"]))
        if item is None or item.kind != "bug":
            return None
        info = await session.scalar(select(BugInfo).where(BugInfo.item_id == item.id).with_for_update())
        if info is None:
            sev = severity_for(item)
            info = BugInfo(
                business_id=ctx.business_id,
                item_id=item.id,
                severity=sev,
                fix_by=item.created_at.date() + timedelta(days=FIX_DAYS[sev]),
            )
            session.add(info)
        if info.fixed_at is not None:
            return None
        info.fixed_at = utcnow()
        info.days_to_fix = (info.fixed_at - item.created_at).days
        await append(
            session,
            business_id=ctx.business_id,
            type="product.bug.fixed",
            actor=AGENT,
            subject=("product_item", item.id),
            data={"item_id": str(item.id), "severity": info.severity, "days_to_fix": info.days_to_fix},
        )
        return {"days_to_fix": info.days_to_fix}


# ---------------------------------------------------------------- analytics


async def ingest_key(session: AsyncSession, business_id: uuid.UUID, *, rotate: bool = False) -> str:
    """The key the product sends events with. Rotating stops the old one."""
    current = await session.scalar(
        select(RoutingKey.key).where(RoutingKey.namespace == "analytics", RoutingKey.business_id == business_id)
    )
    if current and not rotate:
        return current
    if current:
        await session.execute(delete(RoutingKey).where(RoutingKey.namespace == "analytics", RoutingKey.key == current))
    key = "pk_" + secrets.token_urlsafe(24)
    await session.execute(insert(RoutingKey).values(namespace="analytics", key=key, business_id=business_id))
    return key


def hash_user(secret: str, business_id: uuid.UUID, user: str) -> str:
    return hashlib.sha256(f"{secret}:{business_id}:{user}".encode()).hexdigest()[:32]


async def ingest(services: Services, key: str, events: list[dict[str, Any]]) -> int:
    async with services.db.session() as session:
        route = await session.get(RoutingKey, ("analytics", key))
    if route is None:
        raise NotFound("Unknown key")
    secret = keys.lasting(services.settings, "product-user")
    now = utcnow()
    async with services.db.tenant(route.business_id) as session:
        for e in events[:500]:
            at = e.get("at") or now
            if isinstance(at, str):
                at = datetime.fromisoformat(at)
            if at.tzinfo is None:  # a time without a zone is read as UTC
                at = at.replace(tzinfo=UTC)
            if at > now + timedelta(minutes=5):
                at = now
            session.add(
                ProductEvent(
                    business_id=route.business_id,
                    name=str(e["name"])[:80],
                    user_hash=hash_user(secret, route.business_id, str(e["user"])),
                    day=at.date(),
                    occurred_at=at,
                    props={
                        str(k)[:40]: v
                        for k, v in list((e.get("props") or {}).items())[:20]
                        if isinstance(v, (str, int, float, bool))
                    },
                )
            )
    return min(len(events), 500)


async def _active(session: AsyncSession, start: date, end: date) -> int:
    return int(
        await session.scalar(
            select(func.count(func.distinct(ProductEvent.user_hash))).where(
                ProductEvent.day >= start, ProductEvent.day < end
            )
        )
        or 0
    )


async def compute(session: AsyncSession, business: Business, today: date) -> dict[str, Any]:
    funnel_steps = [
        str(x) for x in ((business.settings or {}).get("analytics") or {}).get("funnel", ["signed_up", "activated"])
    ]
    funnel = []
    users: set[str] | None = None
    since = today - timedelta(days=30)
    for step in funnel_steps:
        hit = set(
            (
                await session.execute(
                    select(ProductEvent.user_hash)
                    .where(ProductEvent.name == step, ProductEvent.day >= since)
                    .distinct()
                )
            ).scalars()
        )
        users = hit if users is None else users & hit
        funnel.append({"step": step, "users": len(users)})
    cohorts = []
    signup = funnel_steps[0] if funnel_steps else "signed_up"
    for w in range(4, 0, -1):
        start = today - timedelta(days=7 * (w + 4))
        end = start + timedelta(days=7)
        joined = set(
            (
                await session.execute(
                    select(ProductEvent.user_hash)
                    .where(ProductEvent.name == signup, ProductEvent.day >= start, ProductEvent.day < end)
                    .distinct()
                )
            ).scalars()
        )
        back = set()
        if joined:
            back = set(
                (
                    await session.execute(
                        select(ProductEvent.user_hash)
                        .where(
                            ProductEvent.user_hash.in_(joined),
                            ProductEvent.day >= start + timedelta(days=21),  # their fourth week
                            ProductEvent.day < start + timedelta(days=28),
                        )
                        .distinct()
                    )
                ).scalars()
            )
        cohorts.append(
            {
                "week": start.isoformat(),
                "joined": len(joined),
                "active_week_4": len(back),
                "retention": round(len(back) / len(joined), 3) if joined else None,
            }
        )
    tomorrow = today + timedelta(days=1)
    return {
        "daily_active": await _active(session, today, tomorrow),
        "weekly_active": await _active(session, today - timedelta(days=6), tomorrow),
        "monthly_active": await _active(session, today - timedelta(days=29), tomorrow),
        "funnel": funnel,
        "retention": cohorts,
    }


async def seen_events(session: AsyncSession, today: date) -> list[dict[str, Any]]:
    """The names the product has sent in the last 30 days and how many people did each, so the steps can be
    picked from what really arrives instead of typed from memory. The 50 most used."""
    rows = await session.execute(
        select(ProductEvent.name, func.count(func.distinct(ProductEvent.user_hash)), func.max(ProductEvent.occurred_at))
        .where(ProductEvent.day >= today - timedelta(days=30))
        .group_by(ProductEvent.name)
        .order_by(func.count(func.distinct(ProductEvent.user_hash)).desc(), ProductEvent.name)
        .limit(50)
    )
    return [{"name": n, "users": users, "last_at": at.isoformat()} for n, users, at in rows.all()]


async def weekly(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        today = today_in(business.timezone)
        if await session.scalar(select(ProductEvent.id).limit(1)) is None:
            return
        week = today - timedelta(days=today.weekday())
        body = await compute(session, business, today)
        found = await session.scalar(select(AnalyticsSnapshot).where(AnalyticsSnapshot.week == week))
        if found is not None:
            found.body = body
            return
        session.add(AnalyticsSnapshot(business_id=business_id, week=week, body=body))
        await append(
            session,
            business_id=business_id,
            type="product.analytics.snapshot",
            actor=AGENT,
            subject=None,
            data={"week": week.isoformat(), "weekly_active": body["weekly_active"]},
        )


async def daily(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is not None:
            await triage_bugs(session, business, today_in(business.timezone))
        await session.execute(delete(MonitorCheck).where(MonitorCheck.checked_at < utcnow() - KEEP_CHECKS))


async def numbers(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    shipped = list(
        (
            await session.execute(
                select(Item.created_at, Item.shipped_at)
                .where(Item.shipped_at.is_not(None))
                .order_by(Item.shipped_at.desc())
                .limit(50)
            )
        ).all()
    )
    days = sorted((s - c).days for c, s in shipped)
    open_bugs = await session.scalar(
        select(func.count())
        .select_from(BugInfo)
        .join(Item, Item.id == BugInfo.item_id)
        .where(BugInfo.fixed_at.is_(None), Item.kind == "bug", Item.status.in_(OPEN))
    )
    down = await session.scalar(
        select(func.count()).select_from(Monitor).where(Monitor.status == "down", Monitor.active.is_(True))
    )
    return {
        "tech": {
            "days_request_to_release": days[len(days) // 2] if days else None,
            "open_bugs": open_bugs or 0,
            "monitors_down": down or 0,
        }
    }
