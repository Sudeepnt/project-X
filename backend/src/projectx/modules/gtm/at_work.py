"""What marketing and sales has going on now and next, for the live view."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.gtm.media import Episode, MarketingEvent, Registration
from projectx.modules.gtm.models import (
    AdCampaign,
    Campaign,
    ContentItem,
    Experiment,
    InboxItem,
    NewsletterIssue,
    Post,
    Sequence,
    SequenceEnrollment,
)
from projectx.modules.gtm.platforms import PLATFORMS
from projectx.modules.gtm.reputation import Crisis, Pitch, Story, Talk
from projectx.modules.gtm.sales import HygieneIssue
from projectx.spine.brain.words import count, listed
from projectx.spine.modules import WorkItem
from projectx.spine.twin.models import Deal

EACH = 12  # the most of one kind that are named; a board is read, not scrolled for ever
AHEAD = timedelta(days=14)


def _on(platform: str) -> str:
    return PLATFORMS[platform].label if platform in PLATFORMS else platform.replace("_", " ").capitalize()


async def at_work(session: AsyncSession, business_id: uuid.UUID, now: datetime, private: bool) -> list[WorkItem]:
    out: list[WorkItem] = []
    posts = await session.execute(
        select(Post, ContentItem.title)
        .join(ContentItem, ContentItem.id == Post.content_id)
        .where(Post.business_id == business_id, Post.status.in_(("queued", "publishing")))
        .order_by(Post.scheduled_at, Post.created_at)
        .limit(EACH * 4)
    )
    # The same post on four platforms at one time is one thing to look forward to, not four.
    together: dict[tuple[object, ...], list[tuple[Post, str]]] = {}
    for p, title in posts.tuples():
        together.setdefault((p.content_id, p.status, p.scheduled_at), []).append((p, title))
    for same in list(together.values())[:EACH]:
        p, title = same[0]
        going = p.status == "publishing"
        places = listed([_on(q.platform) for q, _ in same])
        out.append(
            WorkItem(
                key=f"post:{p.id}",
                agent="gtm.publisher",
                title=title,
                plain=f"A post for {places}",
                step=f"Going out on {places}" if going else f"Goes out on {places}",
                column="working" if going else "next",
                at=p.scheduled_at,
                when="starts",
            )
        )
    issues = await session.scalars(
        select(NewsletterIssue)
        .where(NewsletterIssue.business_id == business_id, NewsletterIssue.status.in_(("scheduled", "sending")))
        .order_by(NewsletterIssue.scheduled_at)
        .limit(EACH)
    )
    for issue in issues:
        out.append(
            WorkItem(
                key=f"newsletter:{issue.id}",
                agent="gtm.newsletter",
                title=issue.title,
                plain="A newsletter",
                step="Being sent" if issue.status == "sending" else "Goes out by email",
                column="working" if issue.status == "sending" else "next",
                at=issue.scheduled_at,
                when="starts",
            )
        )
    for c in await session.scalars(
        select(Campaign)
        .where(Campaign.business_id == business_id, Campaign.status == "active")
        .order_by(Campaign.created_at.desc())
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"campaign:{c.id}",
                agent="gtm.campaigns",
                title=c.name,
                plain="A campaign",
                step="Running",
                at=c.starts_on or c.created_at,
            )
        )
    for ad in await session.scalars(
        select(AdCampaign)
        .where(AdCampaign.business_id == business_id, AdCampaign.status == "active")
        .order_by(AdCampaign.created_at.desc())
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"ad:{ad.id}",
                agent="gtm.ads",
                title=ad.name,
                plain="An ad",
                step="Running, and watched for cost",
                at=ad.starts_on or ad.created_at,
            )
        )
    people = await session.execute(
        select(Sequence.id, Sequence.name, func.count(), func.min(SequenceEnrollment.next_run_at))
        .join(SequenceEnrollment, SequenceEnrollment.sequence_id == Sequence.id)
        .where(Sequence.business_id == business_id, SequenceEnrollment.status == "active")
        .group_by(Sequence.id, Sequence.name)
        .order_by(func.count().desc())
        .limit(EACH)
    )
    for sequence_id, name, n, soonest in people.tuples():
        out.append(
            WorkItem(
                key=f"sequence:{sequence_id}",
                agent="gtm.nurture",
                title=name,
                plain="Follow-up messages",
                step=f"Following up with {count(n, 'person', 'people')}",
                at=soonest,
                when="starts",
            )
        )
    for i in await session.scalars(
        select(InboxItem)
        .where(InboxItem.business_id == business_id, InboxItem.status == "open", InboxItem.decision_id.is_(None))
        .order_by(InboxItem.priority, InboxItem.received_at)
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"message:{i.id}",
                agent="gtm.inbox",
                title=f"{i.author_name or i.author_handle or 'Someone'} wrote on {_on(i.platform)}",
                plain=f"A message on {_on(i.platform)}",
                step="Waits for an answer",
                column="needs_you" if i.category else "next",
                at=i.received_at,
                person_id=i.assigned_user_id,
            )
        )
    for e in await session.scalars(
        select(Experiment)
        .where(Experiment.business_id == business_id, Experiment.status == "running")
        .order_by(Experiment.started_at.desc())
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"experiment:{e.id}",
                agent="gtm.experiments",
                title=e.name,
                plain="A test of two versions",
                step="Testing which one works better",
                at=e.started_at,
            )
        )
    coming = await session.execute(
        select(MarketingEvent, func.count(Registration.id))
        .outerjoin(Registration, Registration.event_id == MarketingEvent.id)
        .where(
            MarketingEvent.business_id == business_id, MarketingEvent.status == "open", MarketingEvent.starts_at > now
        )
        .group_by(MarketingEvent.id)
        .order_by(MarketingEvent.starts_at)
        .limit(EACH)
    )
    for event, n in coming.tuples():
        out.append(
            WorkItem(
                key=f"event:{event.id}",
                agent="gtm.events",
                title=event.title,
                plain="An event",
                step=f"{count(n, 'person', 'people')} signed up",
                column="next",
                at=event.starts_at,
                when="starts",
            )
        )
    for episode in await session.scalars(
        select(Episode)
        .where(Episode.business_id == business_id, Episode.status.in_(("planned", "recorded")))
        .order_by(Episode.number)
        .limit(EACH)
    ):
        recorded = episode.status == "recorded"
        out.append(
            WorkItem(
                key=f"episode:{episode.id}",
                agent="gtm.podcast",
                title=episode.title,
                plain="A podcast episode",
                step="Recorded, being made ready" if recorded else "To be recorded",
                column="working" if recorded else "next",
                at=episode.updated_at,
            )
        )
    pitched = await session.execute(
        select(Story.id, Story.headline, func.count(), func.min(Pitch.created_at))
        .join(Pitch, Pitch.story_id == Story.id)
        .where(Story.business_id == business_id, Story.status == "open", Pitch.status == "sent")
        .group_by(Story.id, Story.headline)
        .limit(EACH)
    )
    for story_id, title, n, since in pitched.tuples():
        out.append(
            WorkItem(
                key=f"story:{story_id}",
                agent="gtm.pr",
                title=title,
                plain="A story for the press",
                step=f"Waiting to hear from {count(n, 'journalist', 'journalists')}",
                waits=True,
                at=since,
            )
        )
    for t in await session.scalars(
        select(Talk)
        .where(Talk.business_id == business_id, Talk.status.in_(("applied", "accepted")))
        .order_by(Talk.event_date)
        .limit(EACH)
    ):
        said_yes = t.status == "accepted"
        out.append(
            WorkItem(
                key=f"talk:{t.id}",
                agent="gtm.speaking",
                title=t.event,
                plain="A talk",
                step="You speak there" if said_yes else "Waiting for their answer",
                waits=not said_yes,
                column="next" if said_yes else "working",
                at=t.event_date if said_yes else t.updated_at,
                when="starts" if said_yes else "since",
            )
        )
    for crisis in await session.scalars(
        select(Crisis).where(Crisis.business_id == business_id, Crisis.status == "open").limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"crisis:{crisis.id}",
                agent="gtm.safety",
                title="Many complaints at once",
                plain="Many complaints at once",
                step="Posts are held until you say it is over",
                column="needs_you",
                at=crisis.detected_at,
                late=True,
            )
        )
    for d in await session.scalars(
        select(Deal)
        .where(
            Deal.business_id == business_id,
            Deal.status == "open",
            Deal.next_action.is_not(None),
            Deal.next_action_at.is_not(None),
            Deal.next_action_at < now + AHEAD,
        )
        .order_by(Deal.next_action_at)
        .limit(EACH)
    ):
        assert d.next_action_at is not None
        out.append(
            WorkItem(
                key=f"deal:{d.id}",
                agent="gtm.pipeline",
                title=d.title,
                plain="A sale in progress",
                step=d.next_action or "",
                private_step=True,
                column="next",
                at=d.next_action_at,
                when="due",
                person_id=d.owner_user_id,
                late=d.next_action_at < now,
            )
        )
    gaps, since_gap = (
        await session.execute(
            select(func.count(func.distinct(HygieneIssue.deal_id)), func.min(HygieneIssue.created_at)).where(
                HygieneIssue.business_id == business_id, HygieneIssue.status == "open"
            )
        )
    ).one()
    if gaps:
        out.append(
            WorkItem(
                key="pipeline:gaps",
                agent="gtm.pipeline",
                title=f"{count(gaps, 'sale has', 'sales have')} something missing",
                plain="Sales with something missing",
                step="No next step, no value, or a date that has passed",
                at=since_gap,
            )
        )
    return out
