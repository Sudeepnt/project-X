"""Posting across every business our people look after: what goes out, what is stuck, and who has gone quiet.

As with the rest of the desk, it shows kinds, counts and times only: never a post's words. What an operator can do is
small and safe: send a post that failed once more (its words were already approved), or remind the founder of what
only they can do. Staff also see which platforms are set up for one-click connecting, and what is missing.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.api.deps import AuthDep, ServicesDep
from projectx.kernel.errors import Conflict, Forbidden, NotFound
from projectx.kernel.time import start_of_day_utc, today_in, utcnow
from projectx.modules.gtm.channels.accounts import APP_SETUP, app_ready, redirect_uri
from projectx.modules.gtm.channels.publisher import try_again
from projectx.modules.gtm.models import ChannelAccount, Post
from projectx.modules.gtm.platforms import PLATFORMS
from projectx.spine.bench import clients
from projectx.spine.bench.review import with_us
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.models import Notification
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/bench/posts", tags=["human help: Project X operators"])

READ_AT_ONCE = 200  # businesses; the answer says how many there are, and the rest are found by name
FAILED_SHOWN = 10
FAILED_DAYS = 14  # older ones are history, not work
AHEAD = timedelta(days=7)
QUIET_AFTER = timedelta(days=7)
REMIND_EVERY = timedelta(hours=20)


def _label(platform: str) -> str:
    return PLATFORMS[platform].label if platform in PLATFORMS else platform


async def _one(session: AsyncSession, business: Business, role: str | None) -> dict[str, Any]:
    now = utcnow()
    today = today_in(business.timezone)
    start, end = (
        start_of_day_utc(today, business.timezone),
        start_of_day_utc(today + timedelta(days=1), business.timezone),
    )
    queued = Post.status.in_(("queued", "publishing"))
    going, next_at, week = (
        await session.execute(
            select(
                func.count().filter(queued, Post.scheduled_at < end),
                func.min(Post.scheduled_at).filter(queued),
                func.count().filter(queued, Post.scheduled_at < now + AHEAD),
            )
        )
    ).one()
    out_today, last_out = (
        await session.execute(
            select(func.count().filter(Post.published_at >= start), func.max(Post.published_at)).where(
                Post.status == "published"
            )
        )
    ).one()
    stuck = (
        Post.status == "failed",
        func.coalesce(Post.scheduled_at, Post.updated_at) > now - timedelta(days=FAILED_DAYS),
    )
    failed = list(
        await session.scalars(select(Post).where(*stuck).order_by(Post.scheduled_at.desc()).limit(FAILED_SHOWN))
    )
    failed_total = int(await session.scalar(select(func.count()).select_from(Post).where(*stuck)) or 0)
    cards: dict[str, tuple[int, Any]] = {}
    for action, n, oldest in await session.execute(
        select(Decision.action_type, func.count(), func.min(Decision.created_at))
        .where(
            Decision.action_type.in_(("gtm.publish_post", "gtm.publish_manual")),
            Decision.status == "pending",
            ~with_us(),
        )
        .group_by(Decision.action_type)
    ):
        cards[action] = (int(n), oldest)
    accounts = list(await session.scalars(select(ChannelAccount).where(ChannelAccount.status != "revoked")))
    to_approve, oldest = cards.get("gtm.publish_post", (0, None))
    connected = sorted({a.platform for a in accounts if a.status == "connected"})
    reconnect = sorted({a.platform for a in accounts if a.status == "expired"})
    row = {
        "business_id": str(business.id),
        "name": business.name,
        "practice": business.practice_mode,
        "my_role": role,
        "timezone": business.timezone,
        "today": {"out": int(out_today), "to_go": int(going)},
        "next_at": next_at.isoformat() if next_at else None,
        "week_ahead": int(week),
        "last_out_at": last_out.isoformat() if last_out else None,
        "to_approve": to_approve,
        "oldest_minutes": int((now - oldest).total_seconds() // 60) if oldest else None,
        "by_hand": cards.get("gtm.publish_manual", (0, None))[0],
        "connected": [_label(p) for p in connected],
        "reconnect": [_label(p) for p in reconnect],
        "failed": [
            {
                "post_id": str(p.id),
                "platform": p.platform,
                "platform_label": _label(p.platform),
                "at": p.scheduled_at.isoformat() if p.scheduled_at else None,
                "why": (p.last_error or "")[:300],
                "unsure": bool((p.progress or {}).get("sending")),
                "can_retry": p.platform not in reconnect and not (p.progress or {}).get("sending"),
            }
            for p in failed
        ],
        "failed_total": failed_total,
    }
    # The one thing to look at first. Nothing at all for a business that never posted and never connected anything.
    quiet = bool(accounts) and not week and not to_approve and (last_out is None or last_out < now - QUIET_AFTER)
    row["needs"] = (
        "failed"
        if failed_total
        else "reconnect"
        if reconnect
        else "answer"
        if to_approve
        else "quiet"
        if quiet
        else None
    )
    return row


ORDER = {"failed": 0, "reconnect": 1, "answer": 2, "quiet": 3, None: 4}


@router.get("")
async def across(auth: AuthDep, services: ServicesDep, q: str = "") -> dict[str, Any]:
    """The businesses this person looks after, those that need something first. `total` says how many there are: more
    than are listed means the rest are found by name (`q`)."""
    async with services.db.session() as session:
        found, total = await clients.looked_after(session, auth.user, search=q[:100], limit=READ_AT_ONCE)
    a_few = asyncio.Semaphore(8)  # each business is read on its own, a few at a time

    async def read(business: Business, role: str | None) -> dict[str, Any]:
        async with a_few, services.db.tenant(business.id) as session:
            return await _one(session, business, role)

    rows = await asyncio.gather(*(read(business, role) for business, role in found))
    items = sorted(rows, key=lambda r: (ORDER[r["needs"]], str(r["name"]).lower()))
    return {"items": items, "total": total, "staff": auth.user.is_staff, "quiet_days": QUIET_AFTER.days}


@router.get("/platforms")
async def platforms(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """Staff: for each platform, whether clients can connect it with one click, and what is still missing."""
    if not auth.user.is_staff:
        raise Forbidden("Staff only")
    s = services.settings
    items = []
    for p in PLATFORMS.values():
        if p.kind == "owned":
            continue
        names, made_at = APP_SETUP.get(p.key, ((), ""))
        items.append(
            {
                "key": p.key,
                "label": p.label,
                "ready": app_ready(p.key, s),
                "how": "by_hand" if p.api_posting == "manual_only" else "one_click" if p.oauth else "their_key",
                "settings": list(names),
                "address": redirect_uri(s, p.key) if p.oauth else None,
                "made_at": made_at or None,
                "their_rules": p.approval_notes,
                "review": p.api_posting,
            }
        )
    return {"items": items, "public": s.base_url.startswith("https://")}


@router.post("/{business_id}/{post_id}/retry")
async def retry(business_id: uuid.UUID, post_id: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """Send a failed post again. One that may have gone out is the founder's to answer: they can see the account."""
    async with services.db.session() as session:
        await clients.their_client(session, auth.user, business_id)
    async with services.db.tenant(business_id) as session:
        post = await session.get(Post, post_id, with_for_update=True)
        if post is None:
            raise NotFound("Post not found")
        if post.status == "failed" and (post.progress or {}).get("sending"):
            raise Conflict("It may already be out. Ask the founder to look at their account first.")
        await try_again(session, post)
        await append(
            session,
            business_id=business_id,
            type="gtm.post.changed",
            actor=Actor.user(auth.user.id),
            subject=("post", post.id),
            data={"post_id": str(post.id), "platform": post.platform, "status": "queued"},
        )
    return {"post_id": str(post_id), "status": "queued"}


class RemindIn(BaseModel):
    about: Literal["reconnect", "answer", "unsure"]


@router.post("/{business_id}/remind", status_code=status.HTTP_202_ACCEPTED)
async def remind(business_id: uuid.UUID, body: RemindIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """Tell the founder what only they can do. At most once a day for each thing."""
    async with services.db.session() as session:
        await clients.their_client(session, auth.user, business_id)
    kind = f"post.remind_{body.about}"
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        assert business is not None
        now = await _one(session, business, None)
        unsure = [f for f in now["failed"] if f["unsure"]]
        title, text, link = {
            "reconnect": (
                f"Connect {', '.join(now['reconnect'])} again",
                "Posts wait until you do. It takes a minute.",
                "/channels",
            ),
            "answer": (
                "A post waits for your yes"
                if now["to_approve"] == 1
                else f"{now['to_approve']} posts wait for your yes",
                "They go out only when you say so.",
                "/content?view=needs_review",
            ),
            "unsure": (
                "Did your post go out?",
                "We could not tell. Look at your account, then tell us.",
                "/channels?tab=queue",
            ),
        }[body.about]
        if not {"reconnect": now["reconnect"], "answer": now["to_approve"], "unsure": unsure}[body.about]:
            raise Conflict("There is nothing left to remind them of")
        recent = await session.scalar(
            select(Notification.id)
            .where(Notification.kind == kind, Notification.created_at > utcnow() - REMIND_EVERY)
            .limit(1)
        )
        if recent is not None:
            raise Conflict("They were reminded in the last day")
        await notify(session, business_id, kind=kind, level="warning", title=title, body=text, link=link)
    return {"reminded": body.about}
