"""What a person does with a post after it is written: move it, stop it, ask again, and where it stands.

A post that was approved keeps its approval when only its time changes: the approval is for the words and pictures.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, case, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict, ValidationFailed
from projectx.kernel.time import utcnow, zone
from projectx.modules.gtm.brand.service import current_book
from projectx.modules.gtm.content.checks import run_checks
from projectx.modules.gtm.content.pipeline import CARD_LIFE, propose_publication, scheduled_text, withdraw_manual_cards
from projectx.modules.gtm.goals import restrictions as restrictions_svc
from projectx.modules.gtm.models import ContentItem, ContentVariant, Post
from projectx.spine.bench.review import with_us
from projectx.spine.bench.service import on_decision_moved
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import cancel
from projectx.spine.jobs.queue import cancel_where, enqueue, reschedule
from projectx.spine.ledger.service import Actor, append
from projectx.spine.tenancy.models import Business

JUST_NOW = timedelta(minutes=5)  # a clock a little behind ours still means "now"
WAITING = ("queued", "failed")
# Nothing more happens to these until a person does something.
NEEDS_A_PERSON = frozenset({"to_approve", "by_hand", "needs_picture", "blocked", "unsure", "failed"})


async def _versions(session: AsyncSession, item_ids: Sequence[uuid.UUID]) -> list[ContentVariant]:
    rows = await session.scalars(select(ContentVariant).where(ContentVariant.content_id.in_(item_ids)))
    return list(rows)


async def _posts(session: AsyncSession, item_ids: Sequence[uuid.UUID]) -> list[Post]:
    """Every post of these items, held so the publisher can't pick one up while it is being changed."""
    rows = list(await session.scalars(select(Post).where(Post.content_id.in_(item_ids)).with_for_update()))
    if any(p.status == "publishing" for p in rows):
        raise Conflict("It is being posted right now. Look again in a minute.")
    return rows


async def _second_versions(session: AsyncSession, item: ContentItem) -> list[ContentItem]:
    """The "version B" of a test is its own item that shares the first one's card."""
    rows = await session.scalars(
        select(ContentItem).where(
            ContentItem.business_id == item.business_id,
            ContentItem.source_type == "ab_test",
            ContentItem.source_ref["ab_of"].astext == str(item.id),
        )
    )
    return list(rows)


async def _card(session: AsyncSession, item: ContentItem) -> Decision | None:
    card = await session.get(Decision, item.decision_id) if item.decision_id else None
    return card if card is not None and card.status == "pending" else None


def _nothing_left(versions: list[ContentVariant]) -> bool:
    return bool(versions) and all(v.status == "published" for v in versions)


async def move(session: AsyncSession, business: Business, item: ContentItem, when: datetime, actor: Actor) -> None:
    """Post it at another time. What is queued moves, a waiting card says the new time, and a post nobody could
    approve any more (its time passed, it was turned down, stopped or archived) is asked about again."""
    if when.tzinfo is None:
        when = when.replace(tzinfo=zone(business.timezone))
    now = utcnow()
    if when < now - JUST_NOW:
        raise ValidationFailed("That time has passed. Pick a later one, or post it now.")
    when = max(when, now)
    versions = await _versions(session, [item.id])
    if _nothing_left(versions):
        raise ValidationFailed("It is already posted")
    old = item.planned_for
    tests = await _second_versions(session, item)
    posts = await _posts(session, [item.id])
    waiting = [p for p in posts if p.status in WAITING]
    if any((p.progress or {}).get("sending") for p in waiting):
        raise Conflict("First say if it went out: look at your account, then mark it as live or try again.")
    tz = zone(business.timezone)
    if old is None or old.astimezone(tz).date() != when.astimezone(tz).date():
        rules = await restrictions_svc.active(session, business.id)
        for platform in {v.platform for v in versions if v.status != "published"}:
            broken = await restrictions_svc.publish_violations(
                session, business.id, platform=platform, when=when, tz=business.timezone, restrictions=rules
            )
            if broken:
                raise ValidationFailed(f"Your own rules stop this: {broken[0].message}")

    card = await _card(session, item)
    item.planned_for = when
    for v in versions:
        if v.status != "published":
            v.scheduled_at = when
    for post in waiting:
        post.status, post.last_error, post.scheduled_at = "queued", None, when
        if not await reschedule(session, "gtm.publish", {"post_id": str(post.id)}, when, business_id=business.id):
            await enqueue(
                session,
                "gtm.publish",
                {"post_id": str(post.id)},
                business_id=business.id,
                run_at=when,
                idempotency_key=f"publish:{post.id}:{uuid.uuid4().hex[:6]}",
            )
    if card is not None:
        card.why_now = scheduled_text(when, business.timezone)
        card.wanted_by, card.expires_at = when, when + CARD_LIFE
        await on_decision_moved(session, card)  # if our people have it, their list shows the new time
        for test in tests:  # the second version keeps its distance from the first
            if test.planned_for and old:
                test.planned_for += when - old
            for v in await _versions(session, [test.id]):
                v.scheduled_at = test.planned_for
    elif not waiting and item.status != "idea":
        await ask(session, business, item)
    await append(
        session,
        business_id=business.id,
        type="gtm.content.changed",
        actor=actor,
        subject=("content", item.id),
        data={"content_id": str(item.id), "status": item.status},
    )


async def ask(session: AsyncSession, business: Business, item: ContentItem) -> None:
    """Check the post as it is now and put it in front of a person again."""
    versions = [v for v in await _versions(session, [item.id]) if v.status != "published"]
    if not versions:
        raise ValidationFailed("There is nothing left to post")
    if await _card(session, item) is not None:
        raise Conflict("It is already waiting for a yes")
    if any(p.status in ("queued", "publishing") for p in await _posts(session, [item.id])):
        raise Conflict("It is already on its way")
    await withdraw_manual_cards(session, business.id, [v.id for v in versions], "asked again")
    if item.planned_for is None or item.planned_for < utcnow() - JUST_NOW:
        item.planned_for = utcnow() + timedelta(hours=1)
    for v in versions:
        v.scheduled_at = item.planned_for
    item.decision_id, item.status = None, "draft"
    results = await run_checks(session, business, await current_book(session, business.id), item, versions)
    item.checks = results
    await propose_publication(session, business, item, versions, results)


async def stop(session: AsyncSession, item: ContentItem, actor: Actor, *, archive: bool = False) -> None:
    """Nothing more of this post goes out. The draft stays, so it can be used again."""
    reason = "archived" if archive else "stopped"
    ids = [item.id, *(t.id for t in await _second_versions(session, item))]
    posts = await _posts(session, ids)
    versions = await _versions(session, ids)
    if item.decision_id:
        await cancel(session, item.business_id, item.decision_id, reason=reason)
    await withdraw_manual_cards(session, item.business_id, [v.id for v in versions], reason)
    for post in posts:
        if post.status in WAITING:
            await stop_one(session, post, actor, reason="Stopped by a person")
    for v in versions:
        if v.status in ("scheduled", "manual", "needs_media"):
            v.status = "ready"
    out = any(p.status == "published" for p in posts if p.content_id == item.id)
    item.status = "archived" if archive else "published" if out else "draft"
    await append(
        session,
        business_id=item.business_id,
        type="gtm.content.changed",
        actor=actor,
        subject=("content", item.id),
        data={"content_id": str(item.id), "status": item.status},
    )


async def stop_one(session: AsyncSession, post: Post, actor: Actor, *, reason: str) -> None:
    """One post that waits (or couldn't go out) will not be sent."""
    post.status, post.last_error = "cancelled", reason
    post.progress = {**(post.progress or {}), "sending": None}
    await cancel_where(session, "gtm.publish", {"post_id": str(post.id)}, business_id=post.business_id)
    await append(
        session,
        business_id=post.business_id,
        type="gtm.post.changed",
        actor=actor,
        subject=("post", post.id),
        data={"post_id": str(post.id), "platform": post.platform, "status": "cancelled"},
    )


async def settle(session: AsyncSession, item_id: uuid.UUID) -> None:
    """After one of a post's versions was stopped: published if another is out, a draft again when none waits."""
    item = await session.get(ContentItem, item_id)
    if item is None or item.status != "scheduled":
        return
    await session.flush()
    left = set(await session.scalars(select(Post.status).where(Post.content_id == item_id)))
    if not left & {"queued", "publishing", "failed"}:
        item.status = "published" if "published" in left else "draft"


def may_need_a_person() -> ColumnElement[bool]:
    """Narrows a list to posts whose state could be one of `NEEDS_A_PERSON`; `standings` has the last word."""
    of_item = ContentVariant.content_id == ContentItem.id
    return and_(
        ContentItem.status.not_in(("archived", "idea")),
        or_(
            ContentItem.status.in_(("needs_review", "rejected")),
            ContentItem.checks["outcome"].astext == "blocked",
            exists().where(of_item, ContentVariant.status.in_(("manual", "needs_media"))),
            exists().where(Post.content_id == ContentItem.id, Post.status == "failed"),
        ),
    )


async def standings(session: AsyncSession, items: Sequence[ContentItem]) -> dict[uuid.UUID, dict[str, Any]]:
    """Where each post stands, in one word a screen can explain, and the card a person can answer.

    writing: not written yet · to_approve: waits for a yes · with_us: our people review it · by_hand: a person
    posts it · needs_picture · blocked: the checks stopped it · turned_down · missed: nobody answered in time ·
    scheduled · unsure: it may have gone out · failed · published · removed · archived · draft: stopped, or never
    asked about.
    """
    if not items:
        return {}
    ids = [i.id for i in items]
    cards: dict[uuid.UUID, str] = {}
    wanted = {i.decision_id for i in items if i.decision_id}
    if wanted:
        for card_id, card_status in await session.execute(
            select(Decision.id, case((with_us(), "with_us"), else_=Decision.status)).where(Decision.id.in_(wanted))
        ):
            cards[card_id] = card_status
    versions: dict[uuid.UUID, list[ContentVariant]] = {}
    for v in await _versions(session, ids):
        versions.setdefault(v.content_id, []).append(v)
    posts: dict[uuid.UUID, list[Post]] = {}
    for p in await session.scalars(select(Post).where(Post.content_id.in_(ids))):
        posts.setdefault(p.content_id, []).append(p)
    hand = {str(v.id) for vs in versions.values() for v in vs if v.status in ("manual", "needs_media")}
    open_by_hand: dict[str, uuid.UUID] = {}
    said_done: set[str] = set()  # a person said they posted it; the worker records it a moment later
    if hand:
        for card_id, card_status, payload in await session.execute(
            select(Decision.id, Decision.status, Decision.payload).where(
                Decision.action_type == "gtm.publish_manual",
                Decision.status.in_(("pending", "done")),
                or_(*(Decision.payload["variant_id"].astext == v for v in hand)),
            )
        ):
            if card_status == "pending":
                open_by_hand[str(payload["variant_id"])] = card_id
            else:
                said_done.add(str(payload["variant_id"]))
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for i in items:
        mine, sent = versions.get(i.id, []), posts.get(i.id, [])
        card = cards.get(i.decision_id) if i.decision_id else None
        by_hand = {str(v.id): str(open_by_hand[str(v.id)]) for v in mine if str(v.id) in open_by_hand}
        out[i.id] = {
            "state": _state(i, mine, sent, card, bool(by_hand), any(str(v.id) in said_done for v in mine)),
            "card_id": str(i.decision_id) if card in ("pending", "with_us") else None,
            "hand_cards": by_hand,
        }
    return out


def _state(
    item: ContentItem, versions: list[ContentVariant], posts: list[Post], card: str | None, hand: bool, done: bool
) -> str:
    has = {p.status for p in posts}
    if item.status == "archived":
        return "archived"
    if item.status == "idea":
        return "writing"
    if card == "pending":
        return "to_approve"
    if card == "with_us":
        return "with_us"
    failed = [p for p in posts if p.status == "failed"]
    if any((p.progress or {}).get("sending") for p in failed):
        return "unsure"
    if failed:
        return "failed"
    if has & {"queued", "publishing"} or card in ("approved", "executing"):
        return "scheduled"
    if hand:
        return "needs_picture" if any(v.status == "needs_media" for v in versions) else "by_hand"
    if done or "published" in has:
        return "published"
    if "deleted" in has:
        return "removed"
    if item.status == "published":
        return "published"
    if (item.checks or {}).get("outcome") == "blocked" or item.status == "rejected":
        return "blocked"
    if card == "rejected":
        return "turned_down"
    if card == "expired" or (item.status == "needs_review" and item.decision_id is None):
        return "missed"
    return "draft" if item.status in ("draft", "needs_review") else str(item.status)
