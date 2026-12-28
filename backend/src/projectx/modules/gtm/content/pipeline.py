"""The content pipeline: plan → write → adapt per platform → check → propose for publishing.

Each step is a job, so a slow model call never blocks a request and every failure retries on its
own. Nothing reaches a platform without passing the checks and the policy engine.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import today_in, utcnow
from projectx.modules.gtm.brand.service import current_book
from projectx.modules.gtm.channels.accounts import posting_accounts
from projectx.modules.gtm.content import approval, visuals
from projectx.modules.gtm.content.checks import MEDIA_FORMATS, needs_media, run_checks
from projectx.modules.gtm.content.generate import CoreDraft, VariantDraft, VariantsDraft, adapt_variants, write_core
from projectx.modules.gtm.content.planner import plan_slots
from projectx.modules.gtm.goals import restrictions as restrictions_svc
from projectx.modules.gtm.growth.links import create_link, short_url
from projectx.modules.gtm.models import (
    BrandBook,
    Campaign,
    ContentItem,
    ContentTheme,
    ContentVariant,
    LandingPage,
    Post,
)
from projectx.modules.gtm.platforms import PLATFORMS, in_parts, without_media
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import Proposal, cancel, propose
from projectx.spine.gateway.contracts import ComputeCapReached, ModelsRateLimited
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, RetryLater, job
from projectx.spine.ledger.service import Actor, append
from projectx.spine.memory.service import as_prompt_notes, recall
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("pack:gtm.content")
CARD_LIFE = timedelta(hours=12)  # how long after its time a post can still be approved


def scheduled_text(when: datetime, timezone: str) -> str:
    """'Scheduled for Sun 29 Nov, 9:00 AM IST': the founder's own clock, not UTC."""
    if when <= utcnow() + timedelta(minutes=1):
        return "Goes out as soon as you say yes"
    try:
        local = when.astimezone(ZoneInfo(timezone))
    except (KeyError, ValueError):
        local = when
    hour = local.strftime("%I").lstrip("0") or "12"
    return f"Scheduled for {local:%a %d %b}, {hour}:{local:%M %p} {local.tzname() or ''}".rstrip()


@job("gtm.plan_content", max_attempts=3, timeout_s=300, priority=50)
async def plan_content(ctx: JobContext) -> dict[str, Any] | None:
    business_id = ctx.require_business()
    days = int(ctx.payload.get("days", 7))
    created: list[uuid.UUID] = []
    async with ctx.services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        campaign = await session.get(Campaign, uuid.UUID(ctx.payload["campaign_id"]))
        if business is None or campaign is None or campaign.status != "active":
            return None
        slots = await plan_slots(session, business, campaign, start_day=today_in(business.timezone), days=days)
        for slot in slots:
            item = ContentItem(
                business_id=business_id,
                campaign_id=campaign.id,
                theme_id=slot.theme_id,
                pillar=slot.pillar,
                intent=slot.intent,
                hook_type=slot.hook_type,
                title=f"{slot.theme_name}",
                core_idea="",
                status="idea",
                planned_for=slot.when,
                source_ref={
                    "platforms": slot.platforms,
                    "formats": slot.formats,
                    "mix_kind": slot.mix_kind,
                    "moment": slot.moment,
                    "theme_name": slot.theme_name,
                },
            )
            session.add(item)
            await session.flush()
            created.append(item.id)
            # Generate close to posting time so drafts use fresh learning, but early enough for review.
            run_at = max(utcnow(), slot.when - timedelta(hours=24))
            await enqueue(
                session,
                "gtm.generate_content",
                {"content_id": str(item.id)},
                business_id=business_id,
                run_at=run_at,
                idempotency_key=f"gen:{item.id}",
            )
    return {"planned": len(created)}


async def _landing_link(
    session: AsyncSession, business: Business, item: ContentItem, platform: str, services: Services
) -> str | None:
    if item.intent != "ask" and platform not in ("newsletter", "telegram", "blog"):
        return None
    page = None
    if item.campaign_id:
        page = await session.scalar(
            select(LandingPage).where(LandingPage.campaign_id == item.campaign_id, LandingPage.status == "published")
        )
    destination = f"{services.settings.base_url}/p/{business.slug}/{page.slug}" if page else business.website
    if not destination:
        return None
    link = await create_link(
        session,
        business,
        destination=destination,
        platform=platform,
        campaign_id=item.campaign_id,
        content_id=item.id,
        label=item.title[:200],
    )
    return short_url(services.settings.base_url, link.slug)


async def _make_media(
    services: Services, business: Business, look: visuals.Look, drafts: VariantsDraft, formats: dict[str, str]
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
    """The files for each format these platforms need (each drawn once), and why any couldn't be made."""
    media: dict[str, list[dict[str, Any]]] = {}
    problems: dict[str, str] = {}
    by_platform = {d.platform: d for d in drafts.variants}
    planned = [visuals.Slide(s.heading, s.body) for s in drafts.slides]
    for platform, fmt in formats.items():
        draft = by_platform.get(platform)
        if draft is None or fmt not in MEDIA_FORMATS or fmt in media or fmt in problems:
            continue
        try:
            if fmt not in visuals.SIZES:
                raise ValidationFailed("This format needs your own video")
            slides = visuals.slides_for(fmt, title=draft.title, text=draft.text, parts=draft.thread, slides=planned)
            media[fmt] = await visuals.make(services, business.id, look, fmt, slides)
        except ValidationFailed as exc:
            problems[fmt] = exc.detail
    return media, problems


async def _native_versions(
    services: Services,
    business_id: uuid.UUID,
    content_id: uuid.UUID,
    book: BrandBook | None,
    core: CoreDraft,
    formats: dict[str, str],
) -> VariantsDraft:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        item = await session.get(ContentItem, content_id)
        assert business is not None
        assert item is not None
        links = {p: await _landing_link(session, business, item, p, services) for p in formats}
    link = next((v for v in links.values() if v), None)
    return await adapt_variants(services, business, book, core, formats=formats, link=link)


def _own_files(platform: str, fmt: str, media: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The person's files this version can show. A text on a platform that also takes files keeps them."""
    kinds = {
        "vertical_video": ("video",),
        "long_video": ("video",),
        "doc_carousel": ("document",),
        "channel_post": ("image", "video", "document"),
        "discussion_question": ("image", "video", "document") if platform == "discord" else (),
    }.get(fmt, ("image",) if fmt in MEDIA_FORMATS or fmt == "link_post" else ())
    chosen = [m for m in media if m.get("kind", "image") in kinds]
    return chosen[:1] if fmt in visuals.SINGLE else chosen


def own_words(item: ContentItem, formats: dict[str, str]) -> tuple[CoreDraft, VariantsDraft]:
    """The person's words, exactly, on every platform. Only a text too long for one post is cut into a thread."""
    words = str((item.source_ref or {}).get("words") or "").strip()
    # Built without the writer's length limits: a person's words are never cut short.
    core = CoreDraft.model_construct(
        title=item.title, hook_text="", core_idea="", body=words, cta="", claims=[], hashtags=[], visual_brief=""
    )
    variants = []
    for platform, fmt in formats.items():
        first, *rest = in_parts(platform, words)
        variants.append(
            VariantDraft.model_construct(
                platform=platform, format=fmt, text=first, title=item.title[:200], thread=rest, hashtags=[], alt_text=""
            )
        )
    return core, VariantsDraft.model_construct(variants=variants, slides=[])


@job("gtm.generate_content", max_attempts=5, timeout_s=600, priority=40)
async def generate_content(ctx: JobContext) -> dict[str, Any] | None:
    business_id = ctx.require_business()
    content_id = uuid.UUID(ctx.payload["content_id"])
    services = ctx.services
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        item = await session.get(ContentItem, content_id)
        if business is None or item is None or item.status not in ("idea", "draft"):
            return None
        book = await current_book(session, business_id)
        campaign = await session.get(Campaign, item.campaign_id) if item.campaign_id else None
        theme = await session.get(ContentTheme, item.theme_id) if item.theme_id else None
        lessons = as_prompt_notes(await recall(session, business_id, shelf="cases", kind="decision_rejected", limit=5))
        source = item.source_ref or {}
        slot = {
            "theme_name": theme.name if theme else source.get("theme_name", "General"),
            "pillar": item.pillar,
            "intent": item.intent,
            "hook_type": item.hook_type,
            "mix_kind": source.get("mix_kind", "text"),
            "moment": source.get("moment"),
            "campaign_brief": campaign.brief if campaign else None,
        }
        formats: dict[str, str] = dict(source.get("formats") or {})
        # Imported stories and the owner's own ideas are source material: the only facts a post may use.
        story = source if item.source_type == "imported" or source.get("summary") else None
        exact, own_media = bool(source.get("exact")), list(source.get("media") or [])
    try:
        if exact:
            core, drafts = own_words(item, formats)
        else:
            core = await write_core(services, business, book, slot=slot, source=story, notes=lessons)
            drafts = await _native_versions(services, business_id, content_id, book, core, formats)
    except ComputeCapReached as exc:
        raise RetryLater(3600, "daily compute cap reached") from exc
    except ModelsRateLimited as exc:
        raise RetryLater(exc.retry_after, "model provider rate limit") from exc
    files = {} if own_media else formats  # a person's own files are used as they are; otherwise we draw
    made, problems = await _make_media(services, business, visuals.look_of(business, book), drafts, files)

    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        item = await session.get(ContentItem, content_id)
        assert business is not None
        assert item is not None
        item.title, item.core_idea, item.body, item.cta = core.title, core.core_idea, core.body, core.cta
        item.claims = core.claims
        item.brand_book_version = book.version if book else None
        item.status = "draft"
        by_platform = {d.platform: d for d in drafts.variants}
        variants: list[ContentVariant] = []
        for platform, fmt in formats.items():
            draft = by_platform.get(platform)
            if draft is None:
                continue
            if fmt in problems:  # post the words alone where the platform takes them; elsewhere a person adds a file
                ctx.log.info("content.no_media", platform=platform, format=fmt, reason=problems[fmt])
                use = without_media(platform) or fmt
            else:
                use = fmt
            variant = ContentVariant(
                business_id=business_id,
                content_id=item.id,
                platform=platform,
                format=use,
                title=draft.title or None,
                text=draft.text,
                thread=draft.thread,
                hashtags=draft.hashtags,
                media=_own_files(platform, use, own_media) if own_media else made.get(use, []),
                status="draft",
                scheduled_at=item.planned_for,
            )
            session.add(variant)
            variants.append(variant)
        await session.flush()
        await visuals.register(session, business_id, [m for files in made.values() for m in files])
        results = await run_checks(session, business, book, item, variants)
        item.checks = results
        await append(
            session,
            business_id=business_id,
            type="gtm.content.changed",
            actor=AGENT,
            subject=("content", item.id),
            data={
                "content_id": str(item.id),
                "status": "draft",
                "intent": item.intent,
                "campaign_id": str(item.campaign_id) if item.campaign_id else None,
            },
        )
        await propose_publication(session, business, item, variants, results)
    return {"content_id": str(content_id), "outcome": results["outcome"]}


async def _is_new_kind(session: AsyncSession, item: ContentItem) -> bool:
    published = await session.scalar(
        select(ContentItem.id)
        .where(
            ContentItem.business_id == item.business_id,
            ContentItem.campaign_id == item.campaign_id,
            ContentItem.intent == item.intent,
            ContentItem.status.in_(("scheduled", "published")),
            ContentItem.id != item.id,
        )
        .limit(1)
    )
    return published is None


def _shown_files(variant: ContentVariant) -> list[dict[str, Any]]:
    return [{k: m.get(k) for k in ("key", "url", "kind", "alt_text", "words") if m.get(k)} for m in variant.media or []]


async def propose_publication(
    session: AsyncSession,
    business: Business,
    item: ContentItem,
    variants: list[ContentVariant],
    results: dict[str, Any],
) -> None:
    """One decision per idea (all its platform versions), so the founder's queue stays short."""
    if results["outcome"] == "blocked":
        item.status = "rejected"
        return
    accounts = await posting_accounts(session, business.id)
    api_variants, manual_variants, waiting_for_media = [], [], []
    for v in variants:
        if v.status == "blocked":
            continue
        spec = PLATFORMS.get(v.platform)
        account = accounts.get(v.platform)
        if v.platform in ("newsletter",):
            v.status = "ready"
            continue  # collected into the next newsletter issue
        if needs_media(v):  # the platform would refuse it as it is
            waiting_for_media.append(v)
            continue
        if spec and (spec.api_posting == "manual_only" or account is None):
            manual_variants.append(v)
            continue
        if (
            spec
            and spec.api_posting == "unaudited_private"
            and account
            and not business.practice_mode
            and not (account.capabilities or {}).get("audited")
        ):
            manual_variants.append(v)
            continue
        v.account_id = account.id if account else None
        api_variants.append(v)
    when = item.planned_for or utcnow()
    rules = await restrictions_svc.active(session, business.id)
    violations = []
    for v in api_variants:
        violations += await restrictions_svc.publish_violations(
            session, business.id, platform=v.platform, when=when, tz=business.timezone, restrictions=rules
        )
    review_needed = results["outcome"] == "review"
    if api_variants:
        from projectx.spine.policy.engine import Violation

        if review_needed:
            violations.append(
                Violation("checks_flagged", "The checks flagged something for a person to look at", hard=False)
            )
        outcome = await propose(
            session,
            business.id,
            Proposal(
                action_type="gtm.publish_post",
                title=item.title,
                summary=item.core_idea or item.body[:280],
                payload={
                    "content_id": str(item.id),
                    "variant_ids": [str(v.id) for v in api_variants],
                    "words": {str(v.id): approval.words(v) for v in api_variants},  # what the person sees here
                },
                preview={
                    "intent": item.intent,
                    "pillar": item.pillar,
                    "checks": results,
                    "variants": [
                        {
                            "id": str(v.id),
                            "platform": v.platform,
                            "format": v.format,
                            "text": v.text,
                            "thread": v.thread,
                            "title": v.title,
                            "media": _shown_files(v),
                            "spec": v.spec,
                        }
                        for v in api_variants
                    ],
                },
                new_kind=await _is_new_kind(session, item),
                violations=tuple(violations),
                why_now=scheduled_text(when, business.timezone),
                if_no="It won't be posted; the slot stays empty.",
                undo="Delete the posts from each platform.",
                subject=("content", item.id),
                requested_by="pack:gtm.content",
                priority=40,
                wanted_by=when,
                expires_at=when + CARD_LIFE,
            ),
        )
        item.decision_id = outcome.decision_id
        item.status = {
            "running": "approved",
            "waiting_for_approval": "needs_review",
            "blocked": "rejected",
            "manual_task": "needs_review",
            "shadow": "needs_review",
        }[outcome.status]
    for v in [*manual_variants, *waiting_for_media]:
        spec = PLATFORMS.get(v.platform)
        if v in waiting_for_media:
            reason = "It needs a picture or video. Attach one and it is posted for you, or post it yourself."
        elif v.platform not in accounts:
            reason = "Connect the account to post automatically."
        else:
            reason = f"{spec.label if spec else v.platform} doesn't allow automatic posting yet."
        await propose(
            session,
            business.id,
            Proposal(
                action_type="gtm.publish_manual",
                title=f"Post on {spec.label if spec else v.platform}: {item.title}",
                summary=reason,
                payload={"variant_id": str(v.id)},
                preview={
                    "platform": v.platform,
                    "format": v.format,
                    "text": v.text,
                    "thread": v.thread,
                    "media": _shown_files(v),
                },
                subject=("variant", v.id),
                requested_by="pack:gtm.content",
                priority=60,
                expires_at=when + timedelta(days=2),
            ),
        )
        v.status = "needs_media" if v in waiting_for_media else "manual"
    if not api_variants and item.status == "draft":
        item.status = "needs_review" if manual_variants or waiting_for_media else "approved"


async def withdraw_manual_cards(
    session: AsyncSession, business_id: uuid.UUID, variant_ids: list[uuid.UUID], reason: str
) -> None:
    """Close the "post this yourself" cards of versions that no longer need one."""
    cards = await session.execute(
        select(Decision.id).where(
            Decision.business_id == business_id,
            Decision.action_type == "gtm.publish_manual",
            Decision.status == "pending",
            Decision.payload["variant_id"].astext.in_([str(v) for v in variant_ids]),
        )
    )
    for card in cards.scalars().all():
        await cancel(session, business_id, card, reason=reason)


async def media_added(session: AsyncSession, business: Business, item: ContentItem, variant: ContentVariant) -> None:
    """A post that was waiting for a picture has one now: propose it instead of asking for it to be posted by hand."""
    await withdraw_manual_cards(session, business.id, [variant.id], "a picture was added")
    variant.status = "ready"
    others, others_status = item.decision_id, item.status
    await propose_publication(session, business, item, [variant], {**(item.checks or {}), "outcome": "passed"})
    if others is not None:  # the idea's other versions keep their own decision
        item.decision_id, item.status = others, others_status


async def ask_again(
    session: AsyncSession,
    business: Business,
    item: ContentItem,
    variant_ids: list[uuid.UUID],
    *,
    reason: str,
    held: bool = False,
) -> bool:
    """A post goes out only as a person approved it. When a version's words or pictures change after its card was made
    or approved, the card and anything it queued stop, and the new words go in front of a person. The other versions on
    that card are asked again with it. `held`: the caller already held them back (an approval being carried out that
    doesn't cover the new words). False when nothing was waiting or queued, so there is nothing to ask again."""
    changed = {str(v) for v in variant_ids}
    cards = (
        (
            await session.execute(
                select(Decision).where(
                    Decision.business_id == business.id,
                    Decision.action_type == "gtm.publish_post",
                    Decision.status == "pending",
                    or_(*(Decision.payload.contains({"variant_ids": [v]}) for v in changed)),
                )
            )
        )
        .scalars()
        .all()
    )
    posts = (
        (
            await session.execute(
                select(Post).where(
                    Post.business_id == business.id,
                    Post.variant_id.in_(variant_ids),
                    Post.status.in_(("queued", "failed", "publishing")),
                )
            )
        )
        .scalars()
        .all()
    )
    if not cards and not posts and not held:
        return False
    again = set(changed)
    for card in cards:
        again |= {str(v) for v in (card.payload or {}).get("variant_ids", [])}
        await cancel(session, business.id, card.id, reason=reason)
    for post in posts:
        post.status, post.last_error = "cancelled", reason
        await append(
            session,
            business_id=business.id,
            type="gtm.post.changed",
            actor=AGENT,
            subject=("post", post.id),
            data={"post_id": str(post.id), "platform": post.platform, "status": "cancelled"},
        )
    variants = (
        (await session.execute(select(ContentVariant).where(ContentVariant.id.in_([uuid.UUID(v) for v in again]))))
        .scalars()
        .all()
    )
    by_item: dict[uuid.UUID, list[ContentVariant]] = {}
    for v in variants:
        if v.status in ("published", "blocked"):
            continue
        if v.status == "scheduled":
            v.status = "ready"
        by_item.setdefault(v.content_id, []).append(v)
    for content_id, versions in by_item.items():
        owner = item if content_id == item.id else await session.get(ContentItem, content_id)
        if owner is None:
            continue
        checks = owner.checks or {}
        outcome = "review" if checks.get("outcome") == "review" else "passed"
        await propose_publication(session, business, owner, versions, {**checks, "outcome": outcome})
    return True
