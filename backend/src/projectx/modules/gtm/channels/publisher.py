"""Publishing: schedule approved variants, publish once per account, verify by reading back,
respect platform limits, undo on request, and pull metrics for the learning loop."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import httpcore
import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from projectx.kernel.errors import AppError, NotFound, ValidationFailed
from projectx.kernel.ids import uuid7
from projectx.kernel.time import utcnow
from projectx.modules.gtm.channels.accounts import ensure_fresh
from projectx.modules.gtm.channels.adapters import adapter_for
from projectx.modules.gtm.channels.adapters.base import (
    AdapterContext,
    AdapterError,
    AuthExpired,
    OutcomeUnknown,
    PublishRequest,
)
from projectx.modules.gtm.content import approval
from projectx.modules.gtm.content.fingerprint import band
from projectx.modules.gtm.content.images import fit
from projectx.modules.gtm.learning.patterns import learn_from_post
from projectx.modules.gtm.models import (
    ChannelAccount,
    ContentFingerprint,
    ContentItem,
    ContentVariant,
    Post,
    PostMetricSnapshot,
)
from projectx.modules.gtm.platforms import PLATFORMS
from projectx.modules.gtm.powers import power_on
from projectx.services import Services
from projectx.spine.billing.plans import add_usage, remaining
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor, undoer
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, PermanentFailure, RetryLater, job, periodic
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.service import notify
from projectx.spine.policy import autonomy
from projectx.spine.policy.levels import Level
from projectx.spine.safe_fetch import fetch_file
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

AGENT = Actor.agent("pack:gtm.publisher")
MAX_FILE = 300_000_000
MAX_RUNS = 12  # rate limits and slow processing don't count as failed job attempts, so posts count their own
STUCK_AFTER = timedelta(hours=1)


async def _read_media(services: Services, media: dict[str, Any]) -> tuple[bytes, str]:
    if media.get("key"):
        return await services.blobs.get(str(media["key"]))
    try:
        return await fetch_file(str(media.get("url") or ""), max_bytes=MAX_FILE)
    except (httpcore.TimeoutException, httpcore.NetworkError, httpcore.ProtocolError) as exc:
        raise AdapterError("The media file couldn't be downloaded", retry_after=120) from exc


async def prepare_media(
    services: Services, business_id: uuid.UUID, platform: str, fmt: str, media: list[Any]
) -> list[dict[str, Any]]:
    """Every file with a working link, and pictures changed to what the platform accepts (format, size, shape)."""
    out: list[dict[str, Any]] = []
    for m in media:
        item = {"kind": "image", **dict(m)}
        if item["kind"] == "image":
            data, mime = await _read_media(services, item)
            fitted, new_mime, width, height = await asyncio.to_thread(fit, data, mime, platform, fmt)
            item |= {"width": width, "height": height}
            if fitted is not data or not item.get("key"):
                ext = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif"}.get(new_mime, "webp")
                item["key"] = f"{business_id}/derived/{hashlib.sha256(fitted).hexdigest()[:40]}.{ext}"
                await services.blobs.put(item["key"], fitted, new_mime)
        if item.get("key"):
            item["url"] = services.blobs.signed_url(str(item["key"]), ttl_s=86400)
        out.append(item)
    return out


async def adapter_context(
    services: Services, session: AsyncSession, account: ChannelAccount, purpose: str
) -> AdapterContext:
    """Everything an adapter needs for one piece of work, with a login that is valid right now."""
    s = services.settings
    credentials: dict[str, Any] = {}
    if account.secret_id and account.status != "practice":
        if account.token_expires_at is not None:
            await ensure_fresh(services, account.business_id, account.id)
            await session.refresh(account)
            if account.status == "expired":
                raise AuthExpired(account.last_error or "The connection expired; reconnect the account")
        credentials = await services.vault.borrow(
            session, account.business_id, account.secret_id, purpose=purpose, actor="pack:gtm.publisher"
        )
    settings = dict(account.settings or {})
    # API versions retire every year or two, so they come from the platform's settings, not from the code.
    settings["graph_version"] = s.whatsapp_graph_version if account.platform == "whatsapp" else s.meta_graph_version
    settings["api_version"] = s.linkedin_api_version
    if account.status == "practice":
        business = await session.get(Business, account.business_id)
        settings.setdefault(
            "failure_rate",
            float(((business.settings or {}).get("gtm", {}) if business else {}).get("practice_failure_rate", 0.0)),
        )
    return AdapterContext(
        http=services.http,
        credentials=credentials,
        account_external_id=account.external_id,
        settings=settings,
        business_id=str(account.business_id),
        followers=int(account.followers or 0),
        load=lambda media: _read_media(services, media),
    )


# ------------------------------------------------------------------ scheduling (executor)


@executor("gtm.publish_post")
async def schedule_posts(ctx: ExecutionContext) -> ExecutionResult:
    edits: dict[str, Any] = ctx.payload.get("edits") or {}
    shown: dict[str, Any] = ctx.payload.get("words") or {}  # what the card showed (older cards have none)
    scheduled: list[str] = []
    changed: list[uuid.UUID] = []
    touched: set[uuid.UUID] = set()
    async with ctx.services.db.tenant(ctx.business_id) as session:
        item = await session.get(ContentItem, uuid.UUID(ctx.payload["content_id"]))
        if item is None:
            raise NotFound("Content not found")
        for variant_id in ctx.payload.get("variant_ids", []):
            variant = await session.get(ContentVariant, uuid.UUID(variant_id))
            if variant is None or variant.account_id is None:
                continue
            if variant_id in shown and approval.words(variant) != shown[variant_id]:
                changed.append(variant.id)  # edited after the card was made: this approval doesn't cover it
                continue
            if variant_id in edits and isinstance(edits[variant_id], dict) and edits[variant_id].get("text"):
                variant.text = str(edits[variant_id]["text"])
                item.edited_by_human = True
            run_at = max(variant.scheduled_at or utcnow(), utcnow())
            key = f"{variant.id}:{variant.account_id}"
            approved = approval.words(variant)
            job_key = None
            post_id = await session.scalar(
                insert(Post)
                .values(
                    id=uuid7(),
                    business_id=ctx.business_id,
                    variant_id=variant.id,
                    content_id=variant.content_id,  # an A/B version B lives on its own sibling item
                    account_id=variant.account_id,
                    campaign_id=item.campaign_id,
                    platform=variant.platform,
                    status="queued",
                    scheduled_at=run_at,
                    idempotency_key=key,
                    decision_id=ctx.decision_id,
                    approved_words=approved,
                    metrics={},
                )
                .on_conflict_do_nothing(index_elements=[Post.business_id, Post.idempotency_key])
                .returning(Post.id)
            )
            if post_id is None:
                # Already scheduled once. Only a post that was stopped (its words changed, or it was undone) and
                # never went out is sent again, under this approval.
                old = await session.scalar(
                    select(Post).where(Post.business_id == ctx.business_id, Post.idempotency_key == key)
                )
                if old is None or old.status != "cancelled" or old.published_at is not None:
                    continue
                if old.approved_words != approved:
                    old.progress = {}  # nothing of the old words carries over
                old.status, old.last_error, old.scheduled_at = "queued", None, run_at
                old.decision_id, old.approved_words, old.attempts = ctx.decision_id, approved, 0
                post_id, job_key = old.id, f"publish:{old.id}:{uuid.uuid4().hex[:6]}"
            variant.status = "scheduled"
            touched.add(variant.content_id)
            await enqueue(
                session,
                "gtm.publish",
                {"post_id": str(post_id)},
                business_id=ctx.business_id,
                run_at=run_at,
                idempotency_key=job_key or f"publish:{post_id}",
            )
            await append(
                session,
                business_id=ctx.business_id,
                type="gtm.post.changed",
                actor=AGENT,
                subject=("post", post_id),
                data={
                    "post_id": str(post_id),
                    "platform": variant.platform,
                    "status": "queued",
                    "campaign_id": str(item.campaign_id) if item.campaign_id else None,
                },
            )
            scheduled.append(str(post_id))
        for content_id in touched | ({item.id} if scheduled else set()):
            scheduled_item = item if content_id == item.id else await session.get(ContentItem, content_id)
            if scheduled_item is not None:
                scheduled_item.status = "scheduled"
                scheduled_item.approved_at = scheduled_item.approved_at or utcnow()
        if changed:
            from projectx.modules.gtm.content.pipeline import ask_again

            business = await session.get(Business, ctx.business_id)
            if business is not None:
                reason = "Its words changed after the card was made, so it is asked again."
                await ask_again(session, business, item, changed, reason=reason, held=True)
    return ExecutionResult(
        data={"post_ids": scheduled}, undo_payload={"post_ids": scheduled}, summary=f"{len(scheduled)} posts scheduled"
    )


@undoer("gtm.publish_post")
async def unpublish(ctx: ExecutionContext) -> dict[str, Any]:
    results: dict[str, str] = {}
    for post_id in (ctx.undo_payload or {}).get("post_ids", []):
        outcome = await take_down(ctx.services, ctx.business_id, uuid.UUID(post_id))
        if outcome is not None:
            results[post_id] = outcome
    return results


async def take_down(services: Services, business_id: uuid.UUID, post_id: uuid.UUID) -> str | None:
    """Stop one post, or delete it from the platform when it is out. What happened, or None when there is nothing
    we could do."""
    async with services.db.tenant(business_id) as session:
        post = await session.get(Post, post_id, with_for_update=True)
        if post is None:
            return None
        if post.status in ("queued", "failed"):
            post.status = "cancelled"
            return "cancelled"
        account = await session.get(ChannelAccount, post.account_id) if post.account_id else None
        if account is None or post.external_id is None or post.status == "deleted":
            return None
        external_id = post.external_id
        actx = await adapter_context(services, session, account, "delete post (undo)")
        adapter = adapter_for(account, services.settings)
    try:
        await adapter.delete(actx, external_id)
        outcome = "deleted"
    except (AdapterError, httpx.HTTPError) as exc:
        outcome = f"not deleted: {exc}"
    async with services.db.tenant(business_id) as session:
        fresh = await session.get(Post, post_id)
        if fresh is not None and outcome == "deleted":
            await mark_deleted(session, fresh, AGENT)
    return outcome


async def mark_deleted(session: AsyncSession, post: Post, actor: Actor) -> None:
    post.status = "deleted"
    post.progress = {k: v for k, v in (post.progress or {}).items() if k != "take_down"}
    await append(
        session,
        business_id=post.business_id,
        type="gtm.post.changed",
        actor=actor,
        subject=("post", post.id),
        data={"post_id": str(post.id), "platform": post.platform, "status": "deleted"},
    )


@job("gtm.take_down", max_attempts=1, timeout_s=300, priority=10)
async def take_down_job(ctx: JobContext) -> dict[str, Any]:
    """A person asked for one published post to be deleted. If the platform won't, they are told to do it there."""
    business_id, post_id = ctx.require_business(), uuid.UUID(ctx.payload["post_id"])
    try:
        outcome = await take_down(ctx.services, business_id, post_id)
    except AuthExpired as exc:
        outcome = f"not deleted: {exc}"
    if outcome not in ("deleted", "cancelled"):
        async with ctx.services.db.tenant(business_id) as session:
            post = await session.get(Post, post_id)
            if post is not None and post.status == "published":
                label = PLATFORMS[post.platform].label if post.platform in PLATFORMS else post.platform
                why = (outcome or "").removeprefix("not deleted: ")
                post.progress = {**(post.progress or {}), "take_down": (why or "We can't delete it from here")[:300]}
                await notify(
                    session,
                    business_id,
                    kind="post.not_deleted",
                    level="warning",
                    title=f"A post is still on {label}",
                    body=f"{why[:250] or 'We could not delete it.'} Delete it on {label}, then tell us it is gone.",
                    link=post_link(post),
                )
    return {"outcome": outcome}


# ------------------------------------------------------------------ publishing (job)


async def _published_last_24h(session: AsyncSession, account_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Post)
            .where(
                Post.account_id == account_id,
                Post.status == "published",
                Post.published_at > utcnow() - timedelta(hours=24),
            )
        )
        or 0
    )


def post_link(post: Post | None) -> str:
    """Where a person looks at this post (and can try it again)."""
    return f"/content?item={post.content_id}" if post is not None else "/content"


async def _set_failed(services: Services, business_id: uuid.UUID, post_id: uuid.UUID, reason: str) -> None:
    async with services.db.tenant(business_id) as session:
        post = await session.get(Post, post_id)
        if post is not None:
            post.status, post.last_error = "failed", reason[:2000]


async def _needs_reconnect(services: Services, business_id: uuid.UUID, account_id: uuid.UUID, reason: str) -> None:
    async with services.db.tenant(business_id) as session:
        acct = await session.get(ChannelAccount, account_id)
        if acct is None or acct.status == "expired":
            return  # already told
        acct.status, acct.last_error = "expired", reason
        await notify(
            session,
            business_id,
            kind="account.expired",
            level="critical",
            title=f"Reconnect {acct.name}",
            body="Posting stopped until the account is reconnected.",
            link="/channels",
        )


async def _ask_if_live(services: Services, business_id: uuid.UUID, post_id: uuid.UUID, reason: str) -> None:
    """Posting twice in public is worse than asking: a person looks, then says it's live or sends it again."""
    async with services.db.tenant(business_id) as session:
        post = await session.get(Post, post_id)
        if post is None:
            return
        post.status, post.last_error = "failed", reason[:2000]
        label = PLATFORMS[post.platform].label if post.platform in PLATFORMS else post.platform
        await notify(
            session,
            business_id,
            kind="post.outcome_unknown",
            level="warning",
            title=f"Did this post go live on {label}?",
            body=f"{reason}. Check {label}, then mark it as live or try again.",
            link=post_link(post),
        )


async def _give_up(services: Services, business_id: uuid.UUID, post_id: uuid.UUID, reason: str) -> None:
    """The platform kept failing. Not the agent's mistake, so no incident: just say so."""
    async with services.db.tenant(business_id) as session:
        await notify(
            session,
            business_id,
            kind="post.failed",
            level="warning",
            title="A post couldn't go out",
            body=f"Tried {MAX_RUNS} times. Last answer: {reason[:250]}",
            link=post_link(await session.get(Post, post_id)),
        )


@job("gtm.publish", max_attempts=6, timeout_s=900, priority=10)
async def publish(ctx: JobContext) -> dict[str, Any] | None:
    business_id = ctx.require_business()
    post_id = uuid.UUID(ctx.payload["post_id"])
    services = ctx.services
    account_id: uuid.UUID | None = None
    runs = 0
    try:
        async with services.db.tenant(business_id) as session:
            # Held while we look: a person may be stopping or moving it this very moment.
            post = await session.get(Post, post_id, with_for_update=True)
            # "publishing" here means an earlier run of this job died halfway: its saved progress says how far it got.
            if post is None or post.status not in ("queued", "failed", "publishing"):
                return {"skipped": post.status if post else "missing"}
            owner = await session.get(Business, business_id)
            if owner is not None and not power_on(owner, "publishing"):
                raise RetryLater(3600, "publishing is off; the post waits until it's back on")
            variant = await session.get(ContentVariant, post.variant_id)
            account = await session.get(ChannelAccount, post.account_id) if post.account_id else None
            if variant is None or account is None:
                raise PermanentFailure("account or content missing")
            if post.approved_words and approval.words(variant) != post.approved_words:
                from projectx.modules.gtm.content.pipeline import ask_again

                reason = "Its words changed after they were approved, so it is asked again."
                parent = await session.get(ContentItem, variant.content_id)
                if (
                    owner is None
                    or parent is None
                    or not await ask_again(session, owner, parent, [variant.id], reason=reason)
                ):
                    post.status, post.last_error = "cancelled", reason
                return {"skipped": "changed after approval"}
            if account.status not in ("connected", "practice"):
                label = PLATFORMS[account.platform].label if account.platform in PLATFORMS else account.platform
                raise PermanentFailure(f"{label} has to be connected again")
            if (account.settings or {}).get("paused"):
                raise RetryLater(3600, "account paused by a safety trigger")
            spec = PLATFORMS.get(account.platform)
            if (
                spec
                and spec.daily_post_limit
                and await _published_last_24h(session, account.id) >= spec.daily_post_limit
            ):
                raise RetryLater(3600, f"{spec.label} daily limit reached")
            if owner is not None and await remaining(session, owner, "posts_per_month") == 0:
                await notify(
                    session,
                    business_id,
                    kind="billing.limit_reached",
                    level="warning",
                    title="Monthly post limit reached",
                    body="Posts pause until next month, or upgrade to keep publishing.",
                    link="/settings?tab=plan",
                )
                post.status, post.last_error = "failed", "Monthly post limit reached on your plan"
                return {"failed": "monthly post limit reached"}
            account_id = account.id
            actx = await adapter_context(services, session, account, f"publish post {post.id}")
            adapter = adapter_for(account, services.settings)
            post.status = "publishing"
            post.attempts += 1
            runs = post.attempts
            actx.progress = dict(post.progress or {})
            raw_media = list(variant.media or [])
            request = PublishRequest(
                platform=variant.platform,
                format=variant.format,
                text=variant.text,
                title=variant.title,
                thread=[str(t) for t in (variant.thread or [])],
                ai_label=(variant.spec or {}).get("ai_label", "none"),
                idempotency_key=post.idempotency_key,
            )
            item_simhash = (await session.get(ContentItem, post.content_id)).simhash  # type: ignore[union-attr]

        async def persist(progress: dict[str, Any]) -> None:
            async with services.db.tenant(business_id) as own:
                row = await own.get(Post, post_id)
                if row is not None:
                    row.progress = progress

        actx.persist = persist
        if account.status != "practice":
            request.media = await prepare_media(services, business_id, request.platform, request.format, raw_media)
        else:
            request.media = [dict(m) for m in raw_media]
        result = await adapter.publish(actx, request)
    except PermanentFailure as exc:
        await _set_failed(services, business_id, post_id, str(exc))
        raise
    except AuthExpired as exc:
        await _set_failed(services, business_id, post_id, str(exc))
        if account_id is not None:
            await _needs_reconnect(services, business_id, account_id, str(exc))
        raise PermanentFailure(str(exc)) from exc
    except OutcomeUnknown as exc:
        await _ask_if_live(services, business_id, post_id, str(exc))
        raise PermanentFailure(str(exc)) from exc
    except AppError as exc:  # a file that can't be used: trying again won't change it
        await _set_failed(services, business_id, post_id, exc.detail)
        await _incident(services, business_id, post_id, exc.detail)
        raise PermanentFailure(exc.detail) from exc
    except (AdapterError, httpx.HTTPError) as exc:
        # An httpx error can only come from a call that doesn't post; the saved progress covers the ones that do.
        reason = str(exc) or type(exc).__name__
        await _set_failed(services, business_id, post_id, reason)
        if isinstance(exc, AdapterError) and not exc.retryable:
            await _incident(services, business_id, post_id, reason)
            raise PermanentFailure(reason) from exc
        if runs >= MAX_RUNS:
            await _give_up(services, business_id, post_id, reason)
            raise PermanentFailure(reason) from exc
        wait = exc.retry_after if isinstance(exc, AdapterError) else None
        raise RetryLater(wait or min(30 * 2 ** max(runs - 1, 0), 3600), reason) from exc

    async with services.db.tenant(business_id) as session:
        post = await session.get(Post, post_id)
        assert post is not None
        post.status, post.external_id, post.url, post.published_at = (
            "published",
            result.external_id,
            result.url,
            utcnow(),
        )
        post.last_error = None
        variant = await session.get(ContentVariant, post.variant_id)
        if variant is not None:
            variant.status = "published"
        item = await session.get(ContentItem, post.content_id)
        if item is not None:
            item.status = "published"
        if item_simhash is not None:
            session.add(
                ContentFingerprint(
                    business_id=business_id, simhash=item_simhash, band=band(item_simhash), platform=post.platform
                )
            )
        await add_usage(session, business_id, "posts_per_month")
        await append(
            session,
            business_id=business_id,
            type="gtm.post.changed",
            actor=AGENT,
            subject=("post", post.id),
            data={
                "post_id": str(post.id),
                "platform": post.platform,
                "status": "published",
                "external_ref": result.external_id[:200],
                "campaign_id": str(post.campaign_id) if post.campaign_id else None,
            },
        )
        await enqueue(
            session,
            "gtm.verify_post",
            {"post_id": str(post.id)},
            business_id=business_id,
            run_at=utcnow() + timedelta(seconds=60),
            idempotency_key=f"verify:{post.id}",
        )
    return {"published": result.external_id}


async def _incident(services: Services, business_id: uuid.UUID, post_id: uuid.UUID, detail: str) -> None:
    async with services.db.tenant(business_id) as session:
        await autonomy.demote(
            session,
            business_id,
            "gtm.publish_post",
            reason=f"incident: {detail[:120]}",
            floor=Level.ASK_FIRST,
            incident=True,
        )
        await append(
            session,
            business_id=business_id,
            type="gtm.rule.fired",
            actor=AGENT,
            data={"rule": "publish_refused", "scope": "post", "scope_id": str(post_id), "detail": detail[:300]},
        )
        await notify(
            session,
            business_id,
            kind="post.failed",
            level="warning",
            title="A post was refused",
            body=detail[:300],
            link=post_link(await session.get(Post, post_id)),
        )


@job("gtm.verify_post", max_attempts=4, priority=30)
async def verify_post(ctx: JobContext) -> dict[str, Any] | None:
    """The verifier reads the outcome from the platform, never from our own publish call."""
    business_id = ctx.require_business()
    post_id = uuid.UUID(ctx.payload["post_id"])
    async with ctx.services.db.tenant(business_id) as session:
        post = await session.get(Post, post_id)
        if post is None or post.status != "published" or post.external_id is None:
            return None
        account = await session.get(ChannelAccount, post.account_id) if post.account_id else None
        if account is None:
            return None
        actx = await adapter_context(ctx.services, session, account, f"verify post {post.id}")
        adapter = adapter_for(account, ctx.services.settings)
        external_id = post.external_id
    try:
        live = await adapter.verify(actx, external_id)
    except (AdapterError, httpx.HTTPError) as exc:  # not being able to look is not the same as "not there"
        if ctx.attempt < 4:
            raise RetryLater(600, f"couldn't check the post: {exc}") from exc
        live = None
    async with ctx.services.db.tenant(business_id) as session:
        post = await session.get(Post, post_id)
        assert post is not None
        if live is None:  # accepted by the platform, which won't show it to us: say that, don't claim it was checked
            post.progress = {**(post.progress or {}), "unverifiable": True}
            return {"verified": None}
        if live:
            post.verified_at = utcnow()
            await append(
                session,
                business_id=business_id,
                type="gtm.post.changed",
                actor=Actor.agent("verifier"),
                subject=("post", post.id),
                data={"post_id": str(post.id), "platform": post.platform, "status": "verified"},
            )
            return {"verified": True}
    if ctx.attempt < 3:
        raise RetryLater(300, "post not visible yet")
    async with ctx.services.db.tenant(business_id) as session:
        post = await session.get(Post, post_id)
        if post is not None:
            post.status, post.last_error = "failed", "published but not visible on the platform"
    await _incident(ctx.services, business_id, post_id, "A published post could not be found on the platform")
    return {"verified": False}


# ------------------------------------------------------------------ manual posts and metrics


async def record_manual_post(
    services: Services, business_id: uuid.UUID, variant_id: uuid.UUID, url: str | None
) -> None:
    async with services.db.tenant(business_id) as session:
        variant = await session.get(ContentVariant, variant_id)
        if variant is None:
            return
        item = await session.get(ContentItem, variant.content_id)
        key = f"{variant.id}:manual"
        exists = await session.scalar(
            select(Post.id).where(Post.business_id == business_id, Post.idempotency_key == key)
        )
        if exists:
            return
        post = Post(
            business_id=business_id,
            variant_id=variant.id,
            content_id=variant.content_id,
            account_id=None,
            campaign_id=item.campaign_id if item else None,
            platform=variant.platform,
            status="published",
            url=url,
            published_at=utcnow(),
            verified_at=utcnow() if url else None,
            idempotency_key=key,
            metrics={},
        )
        session.add(post)
        variant.status = "published"
        await session.flush()
        await append(
            session,
            business_id=business_id,
            type="gtm.post.changed",
            actor=Actor.system("manual"),
            subject=("post", post.id),
            data={"post_id": str(post.id), "platform": post.platform, "status": "published"},
        )


@job("gtm.sync_metrics", max_attempts=3, timeout_s=900, priority=70)
async def sync_metrics(ctx: JobContext) -> dict[str, Any] | None:
    business_id = ctx.require_business()
    services = ctx.services
    updated = learned = 0
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        accounts = (
            (
                await session.execute(
                    select(ChannelAccount).where(
                        ChannelAccount.business_id == business_id, ChannelAccount.status.in_(("connected", "practice"))
                    )
                )
            )
            .scalars()
            .all()
        )
        plan: list[tuple[ChannelAccount, AdapterContext, list[tuple[uuid.UUID, str]]]] = []
        for account in accounts:
            posts = (
                await session.execute(
                    select(Post.id, Post.external_id).where(
                        Post.account_id == account.id,
                        Post.status == "published",
                        Post.external_id.is_not(None),
                        Post.published_at > utcnow() - timedelta(days=30),
                    )
                )
            ).all()
            if posts:
                try:
                    actx = await adapter_context(services, session, account, "read post metrics")
                except AdapterError as exc:  # one lost login must not stop the other accounts' numbers
                    ctx.log.warning("metrics.no_login", platform=account.platform, error=str(exc))
                    continue
                plan.append((account, actx, [(pid, str(ext)) for pid, ext in posts]))
        tz = business.timezone if business else "UTC"
    for account, actx, targets in plan:
        adapter = adapter_for(account, services.settings)
        try:
            numbers = await adapter.metrics(actx, [ext for _, ext in targets])
        except (AdapterError, httpx.HTTPError) as exc:
            ctx.log.warning("metrics.failed", platform=account.platform, error=str(exc))
            continue
        async with services.db.tenant(business_id) as session:
            for post_id, external_id in targets:
                values = numbers.get(external_id)
                if not values:
                    continue
                post = await session.get(Post, post_id)
                if post is None:
                    continue
                post.metrics, post.metrics_at = values, utcnow()
                session.add(PostMetricSnapshot(business_id=business_id, post_id=post_id, metrics=values))
                updated += 1
                matured = post.published_at is not None and post.published_at < utcnow() - timedelta(hours=48)
                if matured and await learn_from_post(session, post, tz) is not None:
                    learned += 1
    return {"updated": updated, "learned": learned}


@periodic("gtm.schedule_metrics", every=timedelta(hours=6))
async def schedule_metrics(services: Services, now: datetime) -> None:
    window = now.strftime("%Y%m%d") + str(now.hour // 6)
    async with services.db.session() as session:
        ids = (await session.execute(select(Business.id).where(Business.status == "active"))).scalars().all()
        for business_id in ids:
            await enqueue(
                session, "gtm.sync_metrics", business_id=business_id, idempotency_key=f"metrics:{business_id}:{window}"
            )


@periodic("gtm.stuck_posts", every=timedelta(minutes=30))
async def stuck_posts(services: Services, now: datetime) -> None:
    """A post left in "publishing" (its worker was killed for good) is picked up again, or a person is asked."""
    async with services.db.session() as session:
        ids = (await session.execute(select(Business.id).where(Business.status == "active"))).scalars().all()
    for business_id in ids:
        unclear: list[uuid.UUID] = []
        async with services.db.tenant(business_id) as session:
            rows = (
                await session.execute(
                    select(Post).where(
                        Post.business_id == business_id,
                        Post.status == "publishing",
                        Post.updated_at < utcnow() - STUCK_AFTER,
                    )
                )
            ).scalars()
            for post in rows:
                if (post.progress or {}).get("sending"):
                    unclear.append(post.id)
                    continue
                post.status = "queued"
                await enqueue(
                    session,
                    "gtm.publish",
                    {"post_id": str(post.id)},
                    business_id=business_id,
                    idempotency_key=f"publish:{post.id}:stuck{post.attempts}",
                )
        for post_id in unclear:
            await _ask_if_live(services, business_id, post_id, "The connection was cut off while posting")


@executor("gtm.pause_account")
async def pause_account(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        account = await session.get(ChannelAccount, uuid.UUID(ctx.payload["account_id"]))
        if account is None:
            raise NotFound("Account not found")
        account.settings = {**(account.settings or {}), "paused": True, "paused_reason": ctx.payload.get("reason")}
    return ExecutionResult(
        data={"account_id": ctx.payload["account_id"]},
        summary="Posting paused",
        undo_payload={"account_id": ctx.payload["account_id"]},
    )


@undoer("gtm.pause_account")
async def resume_account(ctx: ExecutionContext) -> dict[str, Any]:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        account = await session.get(ChannelAccount, uuid.UUID((ctx.undo_payload or {})["account_id"]))
        if account is not None:
            account.settings = {
                k: v for k, v in (account.settings or {}).items() if k not in ("paused", "paused_reason")
            }
    return {"resumed": True}


async def try_again(session: AsyncSession, post: Post) -> None:
    """Send a post that failed once more, with the words that were approved."""
    if post.status != "failed":
        raise ValidationFailed("Only failed posts can be retried")
    account = await session.get(ChannelAccount, post.account_id) if post.account_id else None
    if account is None or account.status not in ("connected", "practice"):
        label = PLATFORMS[post.platform].label if post.platform in PLATFORMS else post.platform
        raise ValidationFailed(f"Connect {label} again first, then try once more")
    # Steps already done on the platform are kept, so a retry continues instead of posting the first half again.
    # Asking for a retry also answers "did it go live?" with no.
    post.status, post.last_error, post.progress = "queued", None, {**(post.progress or {}), "sending": None}
    await enqueue(
        session,
        "gtm.publish",
        {"post_id": str(post.id)},
        business_id=post.business_id,
        idempotency_key=f"publish:{post.id}:{uuid.uuid4().hex[:6]}",
    )


def post_view(p: Post) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "variant_id": str(p.variant_id),
        "content_id": str(p.content_id),
        "account_id": str(p.account_id) if p.account_id else None,
        "platform": p.platform,
        "status": p.status,
        "external_id": p.external_id,
        "url": p.url,
        "scheduled_at": p.scheduled_at.isoformat() if p.scheduled_at else None,
        "published_at": p.published_at.isoformat() if p.published_at else None,
        "verified_at": p.verified_at.isoformat() if p.verified_at else None,
        # The platform doesn't let apps read this post back, so nobody claims it was checked.
        "unverifiable": bool((p.progress or {}).get("unverifiable")),
        # The platform never answered: a person has to say whether it is live (POST /posts/{id}/live or /retry).
        "outcome_unknown": p.status == "failed" and bool((p.progress or {}).get("sending")),
        # Someone asked for it to be deleted: "asked" while we try, else why the platform didn't.
        "take_down": (p.progress or {}).get("take_down"),
        "attempts": p.attempts,
        "last_error": p.last_error,
        "metrics": p.metrics,
        "score": p.score,
        "campaign_id": str(p.campaign_id) if p.campaign_id else None,
    }
