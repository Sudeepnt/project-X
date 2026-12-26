"""Customer success (blueprint §6: "help desk; knowledge base; onboarding; health score and churn alerts; renewals and
upsell; feedback to roadmap"; graded by first-reply time, churn, revenue kept and grown from existing customers).

Help desk and feedback-to-roadmap already live in `service.py`. This adds:
- Health score. Every day each paying customer gets a score from 0 to 100, computed in code from what the records
  show: unpaid invoices, support tickets and their mood, satisfaction scores, a project on hold, a subscription past
  due, usage going down, and how long since we last heard from them. The reasons are kept with the score.
- Churn alerts. Falling into red opens a save task for a person (call them, the reasons attached). Coming back to
  green after an alert counts as saved; a cancelled subscription or an ended contract counts as churned.
- Renewals. A customer contract that ends within 60 days and doesn't renew by itself gets a renewal quote (sending
  asks first). Accepting renews the contract for the same term; declining or letting it expire is a lost renewal.
- Upsell. A customer whose usage ran past what's included for two months running, or a healthy customer with a
  renewal due, gets an upsell suggestion with the evidence.
- Customer onboarding. A won deal starts a short plan: welcome, kickoff, first value (a delivered milestone or first
  usage), and a 30-day check-in. Steps tick from the records where they can.
- Help-article gaps. Questions people answered by hand with no help article behind them are grouped each week;
  topics that keep coming back become "write this article" tasks, closed when an article is published.
"""

from __future__ import annotations

import re
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, Index, Integer, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import NotFound
from projectx.kernel.time import today_in, utcnow
from projectx.kernel.words import count
from projectx.modules.ops.models import Article, Project, Ticket
from projectx.services import Services
from projectx.spine.bus import BusContext, on
from projectx.spine.decisions import service as decisions
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact

AGENT = Actor.agent("success")
RED, AMBER = 40, 70
RENEWAL_DAYS = 60
GAP_MIN_TICKETS = 3

SAVE = register_action(
    ActionType(
        key="success.save_customer",
        module="ops",
        pack="success.health",
        title="Talk to a customer at risk",
        description="A person calls or writes to a customer whose health fell to red, with the reasons in hand.",
        default_level=Level.DRAFT,
        max_level=Level.DRAFT,
        reversible=False,
    )
)
WRITE_ARTICLE = register_action(
    ActionType(
        key="success.write_article",
        module="ops",
        pack="success.knowledge",
        title="Write a help article",
        description="Customers keep asking the same thing with no article behind the answer.",
        default_level=Level.DRAFT,
        max_level=Level.DRAFT,
        reversible=True,
        undo="Unpublish the article.",
    )
)


class CustomerHealth(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "cs_health"
    __table_args__ = (Index("uq_cs_health_contact", "business_id", "contact_id", unique=True),)

    contact_id: Mapped[uuid.UUID]
    score: Mapped[int] = mapped_column(Integer)
    band: Mapped[str] = mapped_column(String(6))  # green | amber | red
    reasons: Mapped[list[Any]] = mapped_column(default=list)
    alert_open: Mapped[bool] = mapped_column(default=False)
    alert_decision_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | churned


class Renewal(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "cs_renewals"
    __table_args__ = (Index("uq_cs_renewal", "business_id", "contract_id", "ends_on", unique=True),)

    contract_id: Mapped[uuid.UUID]
    contact_id: Mapped[uuid.UUID | None]
    ends_on: Mapped[date] = mapped_column(Date)
    value_minor: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    quote_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | renewed | lost
    upsell: Mapped[dict[str, Any] | None]


class CustomerOnboarding(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "cs_onboarding"
    __table_args__ = (Index("uq_cs_onboarding_deal", "business_id", "deal_id", unique=True),)

    deal_id: Mapped[uuid.UUID]
    contact_id: Mapped[uuid.UUID | None]
    started_on: Mapped[date] = mapped_column(Date)
    steps: Mapped[list[Any]] = mapped_column(default=list)
    status: Mapped[str] = mapped_column(String(10), default="open")
    completed_at: Mapped[datetime | None]


class ArticleGap(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "cs_article_gaps"
    __table_args__ = (Index("uq_cs_gap_topic", "business_id", "topic", unique=True),)

    topic: Mapped[str] = mapped_column(String(120))
    tickets: Mapped[int] = mapped_column(Integer)
    examples: Mapped[list[Any]] = mapped_column(default=list)  # ticket ids, no text (personal data stays on tickets)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | closed
    decision_id: Mapped[uuid.UUID | None]
    article_id: Mapped[uuid.UUID | None]


class CsEvent(EventData):
    ref_id: str
    status: str
    score: int | None = None


for _k, _d in (
    ("success.health.at_risk", "A customer's health fell to red"),
    ("success.customer.saved", "A customer at risk came back to green"),
    ("success.customer.churned", "A customer left"),
    ("success.renewal.proposed", "A renewal quote was prepared"),
    ("success.renewal.won", "A customer renewed"),
    ("success.renewal.lost", "A renewal was declined or lapsed"),
    ("success.upsell.suggested", "An upsell was suggested with its evidence"),
    ("success.onboarding.completed", "A new customer finished onboarding"),
    ("success.article_gap.found", "A question keeps coming back with no help article"),
    ("success.article_gap.closed", "A help article was written for a gap"),
):
    register_event(_k, _d, CsEvent)


async def _emit(
    session: AsyncSession,
    business_id: uuid.UUID,
    type_: str,
    kind: str,
    ref: uuid.UUID,
    status: str,
    score: int | None = None,
) -> None:
    await append(
        session,
        business_id=business_id,
        type=type_,
        actor=AGENT,
        subject=(kind, ref),
        data={"ref_id": str(ref), "status": status, "score": score},
    )


# ---------------------------------------------------------------- health


async def customers(session: AsyncSession) -> list[uuid.UUID]:
    """Paying customers: anyone with a paid or open invoice, an active subscription or an active customer contract."""
    from projectx.modules.finance.models import Invoice
    from projectx.modules.finance.payments import CustomerSubscription
    from projectx.modules.legal.models import Contract

    ids: set[uuid.UUID] = set()
    for q in (
        select(Invoice.contact_id).where(Invoice.status.in_(("sent", "partially_paid", "overdue", "paid"))),
        select(CustomerSubscription.contact_id).where(
            CustomerSubscription.status.in_(("active", "past_due", "trialing"))
        ),
        select(Contract.contact_id).where(Contract.kind == "customer", Contract.status == "active"),
    ):
        ids |= {x for x in (await session.execute(q)).scalars() if x is not None}
    return sorted(ids)


async def score(session: AsyncSession, contact_id: uuid.UUID, today: date) -> tuple[int, list[str]]:
    """Start at 100 and take off for each warning sign the records show. Every point has a reason."""
    from projectx.modules.finance.models import Invoice
    from projectx.modules.finance.payments import CustomerSubscription
    from projectx.modules.finance.selling import UsageRecord
    from projectx.spine.ledger.models import LedgerEvent

    s, why = 100, []
    overdue = list(
        (
            await session.execute(
                select(Invoice.due_date).where(
                    Invoice.contact_id == contact_id,
                    Invoice.status.in_(("sent", "partially_paid", "overdue")),
                    Invoice.due_date < today,
                )
            )
        ).scalars()
    )
    if overdue:
        late = max((today - d).days for d in overdue if d)
        cut = 30 if late > 30 else 15
        s -= cut
        why.append(f"{count(len(overdue), 'unpaid invoice')}, up to {late} days late (-{cut})")
    since = utcnow() - timedelta(days=30)
    tickets = list(
        (
            await session.execute(
                select(Ticket.sentiment, Ticket.kind, Ticket.csat).where(
                    Ticket.contact_id == contact_id, Ticket.created_at >= since
                )
            )
        ).all()
    )
    angry = sum(t[0] == "negative" for t in tickets)
    problems = sum(t[1] in ("problem", "bug") for t in tickets)
    if angry:
        s -= min(30, 12 * angry)
        why.append(f"{count(angry, 'unhappy ticket')} this month (-{min(30, 12 * angry)})")
    if problems >= 3:
        s -= 10
        why.append(f"{problems} problems reported this month (-10)")
    scores = [t[2] for t in tickets if t[2]]
    if scores and sum(scores) / len(scores) < 3:
        s -= 15
        why.append(f"Satisfaction averaging {sum(scores) / len(scores):.1f} of 5 (-15)")
    if await session.scalar(select(Project.id).where(Project.contact_id == contact_id, Project.status == "on_hold")):
        s -= 15
        why.append("A project is on hold (-15)")
    if await session.scalar(
        select(CustomerSubscription.id).where(
            CustomerSubscription.contact_id == contact_id, CustomerSubscription.status == "past_due"
        )
    ):
        s -= 20
        why.append("Subscription payment failed (-20)")
    recent = int(
        await session.scalar(
            select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
                UsageRecord.contact_id == contact_id, UsageRecord.occurred_on >= today - timedelta(days=30)
            )
        )
        or 0
    )
    before = int(
        await session.scalar(
            select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
                UsageRecord.contact_id == contact_id,
                UsageRecord.occurred_on >= today - timedelta(days=60),
                UsageRecord.occurred_on < today - timedelta(days=30),
            )
        )
        or 0
    )
    if before and recent < before * 0.6:
        s -= 15
        why.append(f"Usage down {100 - recent * 100 // before}% on the month before (-15)")
    last = await session.scalar(
        select(func.max(LedgerEvent.occurred_at)).where(
            LedgerEvent.subject_type == "contact", LedgerEvent.subject_id == str(contact_id)
        )
    )
    if last is not None and (utcnow() - last).days > 60:
        s -= 10
        why.append(f"Nothing heard for {(utcnow() - last).days} days (-10)")
    return max(0, min(100, s)), why


def band_of(value: int) -> str:
    return "red" if value < RED else "amber" if value < AMBER else "green"


async def refresh_health(session: AsyncSession, business: Business, today: date) -> dict[str, int]:
    out = {"scored": 0, "alerts": 0, "saved": 0}
    for cid in await customers(session):
        value, why = await score(session, cid, today)
        band = band_of(value)
        row = await session.scalar(select(CustomerHealth).where(CustomerHealth.contact_id == cid).with_for_update())
        if row is None:
            row = CustomerHealth(business_id=business.id, contact_id=cid, score=value, band=band, reasons=why)
            session.add(row)
            await session.flush()
        if row.status == "churned":
            continue
        row.score, row.band, row.reasons = value, band, why
        out["scored"] += 1
        if band == "red" and not row.alert_open:
            contact = await session.get(Contact, cid)
            name = (contact.name or contact.company or "a customer") if contact else "a customer"
            res = await decisions.propose(
                session,
                business.id,
                decisions.Proposal(
                    action_type=SAVE.key,
                    title=f"{name} may leave: talk to them this week",
                    summary="; ".join(why)[:500],
                    payload={"contact_id": str(cid)},
                    why_now=f"Health {value}/100.",
                    if_no="Customers at risk who hear nothing usually leave.",
                    subject=("contact", cid),
                    requested_by="pack:success.health",
                    priority=10,
                ),
            )
            row.alert_open, row.alert_decision_id = True, res.decision_id
            await _emit(session, business.id, "success.health.at_risk", "contact", cid, band, value)
            out["alerts"] += 1
        elif band == "green" and row.alert_open:
            row.alert_open = False
            await _emit(session, business.id, "success.customer.saved", "contact", cid, band, value)
            out["saved"] += 1
    return out


async def _churn(session: AsyncSession, business_id: uuid.UUID, contact_id: uuid.UUID, why: str) -> None:
    row = await session.scalar(select(CustomerHealth).where(CustomerHealth.contact_id == contact_id).with_for_update())
    if row is None:
        row = CustomerHealth(business_id=business_id, contact_id=contact_id, score=0, band="red", reasons=[why])
        session.add(row)
        await session.flush()
    if row.status == "churned":
        return
    row.status, row.alert_open = "churned", False
    row.reasons = [*row.reasons, why][-10:]
    await _emit(session, business_id, "success.customer.churned", "contact", contact_id, "churned", row.score)


@on("finance.subscription.changed", "success.subscription_churn", when=lambda d: d.get("status") == "canceled")
async def on_cancelled(ctx: BusContext) -> dict[str, Any] | None:
    from projectx.modules.finance.payments import CustomerSubscription

    async with ctx.services.db.tenant(ctx.business_id) as session:
        sub = await session.get(CustomerSubscription, uuid.UUID(ctx.data["subscription_id"]))
        if sub is None or sub.contact_id is None:
            return None
        await _churn(session, ctx.business_id, sub.contact_id, "Subscription cancelled")
        return {"contact_id": str(sub.contact_id)}


# ---------------------------------------------------------------- renewals and upsell


async def _usage_over(session: AsyncSession, contact_id: uuid.UUID, today: date) -> dict[str, Any] | None:
    """Usage past the included units in each of the last two full months."""
    from projectx.modules.finance.selling import UsageMeter, UsageRecord

    first = today.replace(day=1)
    months = [(first - timedelta(days=1)).replace(day=1)]
    months.insert(0, (months[0] - timedelta(days=1)).replace(day=1))
    for meter in (await session.execute(select(UsageMeter).where(UsageMeter.status == "active"))).scalars():
        if not meter.included_units:
            continue
        over = []
        for i, start in enumerate(months):
            end = months[i + 1] if i + 1 < len(months) else first
            used = int(
                await session.scalar(
                    select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
                        UsageRecord.meter_id == meter.id,
                        UsageRecord.contact_id == contact_id,
                        UsageRecord.occurred_on >= start,
                        UsageRecord.occurred_on < end,
                    )
                )
                or 0
            )
            over.append(used - meter.included_units)
        if all(x > 0 for x in over):
            return {"why": "usage", "meter": meter.name, "over_by": over}
    return None


async def renewals(session: AsyncSession, business: Business, today: date) -> int:
    from projectx.modules.finance.selling import create_quote
    from projectx.modules.legal.models import Contract

    made = 0
    due = (
        await session.execute(
            select(Contract).where(
                Contract.kind == "customer",
                Contract.status == "active",
                Contract.auto_renews.is_(False),
                Contract.end_date.is_not(None),
                Contract.end_date <= today + timedelta(days=RENEWAL_DAYS),
                Contract.end_date >= today,
            )
        )
    ).scalars()
    for c in due:
        assert c.end_date is not None
        if await session.scalar(select(Renewal.id).where(Renewal.contract_id == c.id, Renewal.ends_on == c.end_date)):
            continue
        r = Renewal(
            business_id=business.id,
            contract_id=c.id,
            contact_id=c.contact_id,
            ends_on=c.end_date,
            value_minor=c.value_minor,
            currency=c.currency,
        )
        session.add(r)
        await session.flush()
        if c.value_minor > 0:
            q = await create_quote(
                session,
                business,
                lines=[{"description": f"Renewal: {c.title}", "quantity": 1, "unit_minor": c.value_minor}],
                contact_id=c.contact_id,
                valid_days=max(7, (c.end_date - today).days),
                notes=f"Renews {c.title} from {c.end_date + timedelta(days=1):%d %b %Y}.",
                currency=c.currency,
            )
            r.quote_id = q.id
        upsell = await _usage_over(session, c.contact_id, today) if c.contact_id else None
        if upsell is None and c.contact_id:
            health = await session.scalar(select(CustomerHealth).where(CustomerHealth.contact_id == c.contact_id))
            if health is not None and health.band == "green":
                upsell = {"why": "healthy", "score": health.score}
        if upsell:
            r.upsell = upsell
            await _emit(session, business.id, "success.upsell.suggested", "renewal", r.id, "suggested")
        await _emit(session, business.id, "success.renewal.proposed", "renewal", r.id, "open")
        made += 1
    return made


async def _renewal_for(session: AsyncSession, quote_id: str) -> Renewal | None:
    found: Renewal | None = await session.scalar(
        select(Renewal).where(Renewal.quote_id == uuid.UUID(quote_id)).with_for_update()
    )
    return found


@on("finance.quote.accepted", "success.renewal_won")
async def on_quote_accepted(ctx: BusContext) -> dict[str, Any] | None:
    from projectx.modules.legal.models import Contract

    async with ctx.services.db.tenant(ctx.business_id) as session:
        r = await _renewal_for(session, ctx.data["quote_id"])
        if r is None or r.status != "open":
            return None
        c = await session.get(Contract, r.contract_id, with_for_update=True)
        if c is not None and c.end_date is not None:
            term = (c.end_date - c.start_date) if c.start_date else timedelta(days=365)
            c.start_date, c.end_date = c.end_date + timedelta(days=1), c.end_date + term + timedelta(days=1)
        r.status = "renewed"
        await _emit(session, ctx.business_id, "success.renewal.won", "renewal", r.id, "renewed")
        return {"renewal_id": str(r.id)}


@on("finance.quote.declined", "success.renewal_declined")
async def on_quote_declined(ctx: BusContext) -> dict[str, Any] | None:
    return await _lost(ctx)


@on("finance.quote.expired", "success.renewal_lapsed")
async def on_quote_expired(ctx: BusContext) -> dict[str, Any] | None:
    return await _lost(ctx)


async def _lost(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        r = await _renewal_for(session, ctx.data["quote_id"])
        if r is None or r.status != "open":
            return None
        r.status = "lost"
        await _emit(session, ctx.business_id, "success.renewal.lost", "renewal", r.id, "lost")
        if r.contact_id:
            await _churn(session, ctx.business_id, r.contact_id, "Did not renew")
        return {"renewal_id": str(r.id)}


# ---------------------------------------------------------------- customer onboarding

PLAN = (
    ("welcome", "Welcome note sent with what happens next", 1),
    ("kickoff", "Kickoff held", 7),
    ("first_value", "First result delivered (a milestone or first use)", 30),
    ("check_in", "30-day check-in: is it working for them?", 30),
)


@on("gtm.deal.changed", "success.start_customer_onboarding", when=lambda d: d.get("status") == "won")
async def on_won(ctx: BusContext) -> dict[str, Any] | None:
    from projectx.spine.twin.models import Deal

    async with ctx.services.db.tenant(ctx.business_id) as session:
        deal = await session.get(Deal, uuid.UUID(ctx.data["deal_id"]))
        business = await session.get(Business, ctx.business_id)
        if deal is None or business is None:
            return None
        if await session.scalar(select(CustomerOnboarding.id).where(CustomerOnboarding.deal_id == deal.id)):
            return None
        today = today_in(business.timezone)
        ob = CustomerOnboarding(
            business_id=business.id,
            deal_id=deal.id,
            contact_id=deal.contact_id,
            started_on=today,
            steps=[
                {"key": k, "title": t, "due": (today + timedelta(days=d)).isoformat(), "done_at": None, "by": None}
                for k, t, d in PLAN
            ],
        )
        session.add(ob)
        await session.flush()
        return {"onboarding_id": str(ob.id)}


async def tick_onboarding(
    session: AsyncSession, business_id: uuid.UUID, ob: CustomerOnboarding, key: str, by: str
) -> CustomerOnboarding:
    steps = [dict(s) for s in ob.steps]
    step = next((s for s in steps if s["key"] == key), None)
    if step is None:
        raise NotFound("No such step")
    if not step["done_at"]:
        step["done_at"], step["by"] = utcnow().isoformat(), by
    ob.steps = steps
    if ob.status == "open" and all(s["done_at"] for s in steps):
        ob.status, ob.completed_at = "done", utcnow()
        await _emit(session, business_id, "success.onboarding.completed", "customer_onboarding", ob.id, "done")
    return ob


async def _auto_onboarding(session: AsyncSession, business_id: uuid.UUID, today: date) -> None:
    from projectx.modules.finance.selling import UsageRecord

    rows = (await session.execute(select(CustomerOnboarding).where(CustomerOnboarding.status == "open"))).scalars()
    for ob in rows:
        pending = {s["key"] for s in ob.steps if not s["done_at"]}
        if "kickoff" in pending and await session.scalar(
            select(Project.id).where(Project.deal_id == ob.deal_id, Project.kickoff_event_id.is_not(None))
        ):
            await tick_onboarding(session, business_id, ob, "kickoff", "records")
        if "first_value" in pending and ob.contact_id:
            from projectx.modules.ops.models import Task

            delivered = await session.scalar(
                select(Task.id)
                .join(Project, Project.id == Task.project_id)
                .where(Project.deal_id == ob.deal_id, Task.milestone.is_(True), Task.status == "done")
            )
            used = await session.scalar(select(UsageRecord.id).where(UsageRecord.contact_id == ob.contact_id).limit(1))
            if delivered or used:
                await tick_onboarding(session, business_id, ob, "first_value", "records")


# ---------------------------------------------------------------- help-article gaps

STOP = frozenset(
    (
        "a",
        "an",
        "the",
        "to",
        "of",
        "for",
        "and",
        "or",
        "in",
        "on",
        "my",
        "our",
        "your",
        "is",
        "are",
        "was",
        "be",
        "how",
        "do",
        "does",
        "can",
        "i",
        "we",
        "it",
        "with",
        "not",
        "no",
        "from",
        "at",
        "this",
        "that",
        "why",
        "what",
        "when",
        "where",
        "please",
        "help",
        "need",
        "want",
        "get",
    )
)


def topic_of(text: str) -> str:
    words = [w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in STOP]
    return " ".join(sorted(set(words[:4]))[:3])


async def find_gaps(session: AsyncSession, business: Business) -> int:
    since = utcnow() - timedelta(days=60)
    rows = (
        await session.execute(
            select(Ticket.id, Ticket.subject, Ticket.summary).where(
                Ticket.status == "solved", Ticket.article_id.is_(None), Ticket.created_at >= since
            )
        )
    ).all()
    groups: dict[str, list[str]] = {}
    for tid, subject, summary in rows:
        t = topic_of(summary or subject)
        if t:
            groups.setdefault(t, []).append(str(tid))
    made = 0
    open_ones = 0  # the five most-asked that still have no article; a covered one no longer takes a place
    for topic, ids in Counter({k: len(v) for k, v in groups.items()}).most_common():
        if ids < GAP_MIN_TICKETS or open_ones >= 5:
            break
        gap = await session.scalar(select(ArticleGap).where(ArticleGap.topic == topic).with_for_update())
        if gap is not None:
            gap.tickets, gap.examples = ids, groups[topic][:10]
            open_ones += gap.status == "open"
            continue
        open_ones += 1
        gap = ArticleGap(business_id=business.id, topic=topic, tickets=ids, examples=groups[topic][:10])
        session.add(gap)
        await session.flush()
        res = await decisions.propose(
            session,
            business.id,
            decisions.Proposal(
                action_type=WRITE_ARTICLE.key,
                title=f"Write a help article about “{topic}” ({ids} customers asked)",
                payload={"gap_id": str(gap.id)},
                why_now=f"{ids} questions in two months were answered by hand.",
                if_no="People keep answering the same question.",
                subject=("article_gap", gap.id),
                requested_by="pack:success.knowledge",
                priority=60,
            ),
        )
        gap.decision_id = res.decision_id
        await _emit(session, business.id, "success.article_gap.found", "article_gap", gap.id, "open")
        made += 1
    return made


async def close_gaps(session: AsyncSession, business_id: uuid.UUID) -> int:
    """An article published after the gap was found, whose words cover the topic, closes it."""
    n = 0
    for gap in (
        await session.execute(select(ArticleGap).where(ArticleGap.status == "open").with_for_update())
    ).scalars():
        words = gap.topic.split()
        art = await session.scalar(
            select(Article)
            .where(
                Article.published.is_(True),
                Article.created_at >= gap.created_at,
                Article.search.op("@@")(func.plainto_tsquery("english", " ".join(words))),
            )
            .limit(1)
        )
        if art is not None:
            gap.status, gap.article_id = "closed", art.id
            await _emit(session, business_id, "success.article_gap.closed", "article_gap", gap.id, "closed")
            n += 1
    return n


async def manual_done(services: Services, business_id: uuid.UUID, decision: Any) -> None:
    """A save call or an article task was marked done by a person."""
    if decision.action_type == WRITE_ARTICLE.key:
        async with services.db.tenant(business_id) as session:
            await close_gaps(session, business_id)


# ---------------------------------------------------------------- cycles


async def daily(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        today = today_in(business.timezone)
        await refresh_health(session, business, today)
        await renewals(session, business, today)
        await _auto_onboarding(session, business_id, today)
        await close_gaps(session, business_id)


async def weekly(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is not None:
            await find_gaps(session, business)


async def numbers(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    result = await session.execute(
        select(CustomerHealth.band, func.count()).where(CustomerHealth.status == "active").group_by(CustomerHealth.band)
    )
    bands: dict[str, int] = {str(band): int(n) for band, n in result.all()}
    churned = await session.scalar(
        select(func.count()).select_from(CustomerHealth).where(CustomerHealth.status == "churned")
    )
    return {
        "success": {
            "green": bands.get("green", 0),
            "amber": bands.get("amber", 0),
            "red": bands.get("red", 0),
            "churned": churned or 0,
        }
    }
