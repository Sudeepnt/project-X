"""Knowing something broke before a client tells us.

Checks of our own engine: is the scheduler alive, is work piling up, did jobs give up, is mail leaving, is the
database near its limits, was any record tampered with, and what will stop working by itself on a known date. Nothing
here reads a client's data. Staff see it all at ``/api/v1/platform/health``; ``/healthz/deep`` answers only yes or no,
for an outside monitor (the one thing that notices when all of this is down).

When a check stays bad for two rounds, ``PX_OPS_EMAIL`` gets one mail, and another when it is good again.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

import structlog
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from projectx.kernel.time import utcnow
from projectx.spine.jobs.registry import periodic
from projectx.spine.mailbox.platform_bounces import PlatformCursor

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from projectx.services import Services
    from projectx.settings import Settings

log = structlog.get_logger("health")
State = Literal["good", "warning", "bad"]
HEARTBEAT, ALERTS, BROKEN = "scheduler", "platform-health", "ledger-broken"


@dataclass(frozen=True, slots=True)
class Check:
    key: str
    title: str
    state: State
    says: str
    what_to_do: str = ""


async def _cursor(session: AsyncSession, name: str) -> PlatformCursor | None:
    return await session.get(PlatformCursor, name)


async def note(session: AsyncSession, name: str, data: dict[str, Any]) -> None:
    stmt = insert(PlatformCursor).values(name=name, data=data, updated_at=utcnow())
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=[PlatformCursor.name], set_={"data": stmt.excluded.data, "updated_at": utcnow()}
        )
    )


@periodic("spine.heartbeat", every=timedelta(minutes=1))
async def heartbeat(services: Services, now: datetime) -> None:
    async with services.db.session() as session:
        await note(session, HEARTBEAT, {})


def _minutes(n: int) -> str:
    return "a minute" if n == 1 else f"{n} minutes"


async def _scheduler(session: AsyncSession, now: datetime) -> Check:
    row = await _cursor(session, HEARTBEAT)
    title, fix = "The clock that starts work", "Start a worker (projectx worker); one of them keeps the clock."
    if row is None:
        return Check("scheduler", title, "bad", "It has never run here.", fix)
    minutes = int((now - row.updated_at).total_seconds() // 60)
    if minutes >= 5:
        return Check("scheduler", title, "bad", f"It last ran {_minutes(minutes)} ago.", fix)
    return Check("scheduler", title, "good", "Running.")


async def _queue(session: AsyncSession) -> Check:
    row = (
        await session.execute(
            text(
                "SELECT count(*) AS n, COALESCE(EXTRACT(EPOCH FROM now() - min(run_at)), 0)::int AS wait "
                "FROM jobs WHERE status = 'queued' AND run_at <= now()"
            )
        )
    ).one()
    minutes = row.wait // 60
    state: State = "bad" if minutes >= 30 else "warning" if minutes >= 10 else "good"
    says = f"{row.n} waiting; the oldest for {_minutes(minutes)}." if row.n else "Nothing is waiting."
    return Check("queue", "Work waiting to be done", state, says, "Add workers." if state != "good" else "")


async def _gave_up(session: AsyncSession) -> Check:
    rows = (
        await session.execute(
            text(
                "SELECT kind, count(*) AS n FROM jobs "
                "WHERE status = 'dead' AND finished_at > now() - interval '24 hours' "
                "GROUP BY kind ORDER BY n DESC LIMIT 5"
            )
        )
    ).all()
    total = sum(r.n for r in rows)
    if not total:
        return Check("gave_up", "Work that gave up today", "good", "None.")
    says = ", ".join(f"{r.kind} ({r.n})" for r in rows)
    return Check(
        "gave_up", "Work that gave up today", "bad" if total >= 20 else "warning", says, "Read the jobs' last_error."
    )


async def _mail(session: AsyncSession) -> Check:
    stuck = int(
        await session.scalar(
            text("SELECT count(*) FROM jobs WHERE kind = 'spine.send_email' AND status = 'queued' AND attempts >= 3")
        )
        or 0
    )
    if not stuck:
        return Check("mail", "Mail leaving", "good", "Leaving as it should.")
    return Check(
        "mail", "Mail leaving", "bad" if stuck >= 5 else "warning", f"{stuck} mails failed three times or more.",
        "Check the mail provider and PX_SMTP_*.",
    )  # fmt: skip


async def _database(session: AsyncSession) -> Check:
    row = (
        await session.execute(
            text(
                "SELECT (SELECT count(*) FROM pg_stat_activity) AS used, "
                "current_setting('max_connections')::int AS most, pg_database_size(current_database()) AS size"
            )
        )
    ).one()
    share = row.used / row.most
    state: State = "bad" if share >= 0.9 else "warning" if share >= 0.75 else "good"
    says = f"{row.used} of {row.most} connections in use; {row.size / 1e9:.1f} GB."
    return Check(
        "database", "Database", state, says, "Fewer connections per server, or a pooler." if share >= 0.75 else ""
    )


async def _records(session: AsyncSession) -> Check:
    row = await _cursor(session, BROKEN)
    broken = (row.data if row else {}).get("businesses") or {}
    if not broken:
        return Check("records", "The permanent record", "good", "Every check passed.")
    return Check(
        "records", "The permanent record", "bad", f"It does not add up for {len(broken)} businesses.",
        "Someone changed the database by hand, or it was restored badly. Run: projectx verify-ledger <business>.",
    )  # fmt: skip


def _disk(settings: Settings) -> Check | None:
    if settings.blob_backend != "local":
        return None
    try:
        disk = shutil.disk_usage(settings.blob_dir)
    except OSError:
        return None  # nothing stored yet
    left = disk.free / disk.total
    state: State = "bad" if left < 0.05 else "warning" if left < 0.12 else "good"
    return Check(
        "disk", "Room for files", state, f"{left:.0%} left.", "Clear space or move files to S3." if left < 0.12 else ""
    )


# Google retires each version of its ads interface on a published date. Add a line when we move to a new one.
GOOGLE_ADS_ENDS = {"v25": date(2027, 8, 1)}


def ends(settings: Settings) -> list[tuple[str, date]]:
    """What stops by itself on a day we know: the versions of other companies' interfaces that we are set to use."""
    out: list[tuple[str, date]] = []
    if m := re.fullmatch(r"(20\d\d)(0[1-9]|1[0-2])", settings.linkedin_api_version):  # about a year each
        out.append((f"LinkedIn version {settings.linkedin_api_version}", date(int(m[1]) + 1, int(m[2]), 1)))
    if day := GOOGLE_ADS_ENDS.get(settings.google_ads_api_version):
        out.append((f"Google Ads version {settings.google_ads_api_version}", day))
    return out


def _ending(settings: Settings, today: date) -> Check:
    near = [(name, day) for name, day in ends(settings) if (day - today).days <= 90]
    title = "Things that end by themselves"
    if not near:
        first = min(ends(settings), key=lambda x: x[1], default=None)
        return Check("ending", title, "good", f"Next: {first[0]}, around {first[1]:%B %Y}." if first else "None known.")
    late = any((day - today).days <= 14 for _, day in near)
    says = "; ".join(f"{name} ends around {day:%B %Y}" for name, day in near)
    return Check(
        "ending", title, "bad" if late else "warning", says, "Move to the newer version in the settings, and test."
    )


async def checks(services: Services, now: datetime | None = None) -> list[Check]:
    now = now or utcnow()
    async with services.db.session() as session:
        found = [
            await _scheduler(session, now),
            await _queue(session),
            await _gave_up(session),
            await _mail(session),
            await _database(session),
            await _records(session),
        ]
    if (disk := _disk(services.settings)) is not None:
        found.append(disk)
    found.append(_ending(services.settings, now.date()))
    return found


def worst(found: list[Check]) -> State:
    states = {c.state for c in found}
    return "bad" if "bad" in states else "warning" if "warning" in states else "good"


def view(found: list[Check]) -> dict[str, Any]:
    order = {"bad": 0, "warning": 1, "good": 2}
    return {"state": worst(found), "checks": [asdict(c) for c in sorted(found, key=lambda c: order[c.state])]}


async def alive(services: Services) -> bool:
    """For an outside monitor: the database answers, the clock runs and work is not stuck."""
    async with services.db.session() as session:
        return "bad" not in {(await _scheduler(session, utcnow())).state, (await _queue(session)).state}


@periodic("spine.platform_health", every=timedelta(minutes=5))
async def watch(services: Services, now: datetime) -> None:
    found = await checks(services, now)
    async with services.db.session() as session:
        row = await _cursor(session, ALERTS)
        before: dict[str, int] = dict((row.data if row else {}).get("bad") or {})
        bad = {c.key: before.get(c.key, 0) + 1 for c in found if c.state == "bad"}
        started = [c for c in found if bad.get(c.key) == 2]
        over = [c for c in found if c.key not in bad and before.get(c.key, 0) >= 2]
        await note(session, ALERTS, {"bad": bad})
        for c in started:
            log.error("platform.bad", check=c.key, says=c.says)
        if services.settings.ops_email and (started or over):
            from projectx.spine.lifecycle import queue_email
            from projectx.spine.mail import render

            subject = f"Broken: {started[0].title}" if started else f"Working again: {over[0].title}"
            lines = [f"{c.title}: {c.says} {c.what_to_do}".strip() for c in started]
            lines += [f"{c.title}: working again. {c.says}" for c in over]
            await queue_email(
                session,
                to=services.settings.ops_email,
                subject=subject,
                html=render(
                    "email/action.html", title=subject, name="team", body=" ".join(lines), action_label="Open the desk",
                    action_url=f"{services.settings.web_url}/desk", app_name=services.settings.app_name,
                ),
                text="\n".join(lines),
            )  # fmt: skip


async def record_chain(services: Services, business_id: Any, problem: str | None) -> None:
    """Remember which businesses' records failed their check (ids and the kind of problem only)."""
    async with services.db.session() as session:
        row = await _cursor(session, BROKEN)
        broken = dict((row.data if row else {}).get("businesses") or {})
        if (broken.get(str(business_id)) or None) == problem:
            return
        broken.pop(str(business_id), None)
        if problem:
            broken[str(business_id)] = problem
        await note(session, BROKEN, {"businesses": broken})
