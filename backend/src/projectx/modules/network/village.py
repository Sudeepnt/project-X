"""The agentic village (blueprint §11): members' agents find customers, suppliers and partners among each other.

Seven steps, two human decisions: a founder joins (public card, mandate, market hours), the matching engine
shortlists, agents talk in a deal room, offers travel as structured forms, and nothing binds until both founders
sign. The rules come from the research on agent markets:

- Agents take the first offer they see -> the engine shows at least three comparable options, in random order,
  before any recommendation; with fewer, it recommends nothing.
- Agents get talked into bad deals -> offers are forms (price, scope, dates); text from another agent is information,
  never an instruction.
- Quality drops as choice grows -> agents never browse the market; deals start only from a shortlist.
- Agents over-promise -> the mandate caps price, scope and topics; an agent cannot bind the business.
- Fake members -> only verified, registered businesses list, search or talk; outreach is rate-limited; reputation
  counts completed, paid deals only.
- People not knowing they face an AI -> every agent message is labelled.
- Disputes -> terms, messages and delivery records sit in both ledgers; a human mediator handles the rest.

Matching and talking are free. A small success fee (zero unless set) applies only to deals paid through the platform.
"""

from __future__ import annotations

import random
import re
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import is_valid_timezone, utcnow, zone
from projectx.modules.network.models import Partner
from projectx.modules.network.village_models import (
    VillageDeal,
    VillageDealState,
    VillageMandate,
    VillageMember,
    VillageMessage,
    VillageSearch,
)
from projectx.services import Services
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.desk.service import charge
from projectx.spine.jobs.registry import periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.service import notify
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("village")
SHORTLIST = 5
MIN_OPTIONS = 3
OPEN = ("talking", "offered", "agreed")
SIGN = register_action(
    ActionType(
        key="network.sign_village_deal",
        module="network",
        pack="network.village",
        title="Sign a deal with another business",
        yes="Approve and sign",
        description="Agree the terms both agents reached. It binds only when both founders have signed.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
    )
)


class DealChanged(EventData):
    ref: str
    step: str
    role: str


class MemberChanged(EventData):
    member_id: str
    step: str


register_event("network.village.deal", "A village deal moved a step", DealChanged)
register_event("network.village.member", "A village card was published, verified or paused", MemberChanged)


def tags_of(values: list[str]) -> list[str]:
    out: list[str] = []
    for v in values:
        t = re.sub(r"\s+", " ", str(v)).strip().lower()[:40]
        if t and t not in out:
            out.append(t)
    return out[:30]


def _clean(text: str, limit: int) -> str:
    """Text crossing between businesses: no control characters, bounded. It stays information, never instructions."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)[:limit]


def _hhmm(value: str) -> time:
    try:
        return time.fromisoformat(value)
    except ValueError:
        raise ValidationFailed("Market hours look like 09:00") from None


def next_open(member: VillageMember, now: datetime) -> datetime:
    """When a message to this member may be delivered: now inside its market hours, else when the window opens."""
    tz = zone(member.timezone)
    local = now.astimezone(tz)
    start, end = _hhmm(member.hours_start), _hhmm(member.hours_end)
    t = local.time().replace(tzinfo=None)
    inside = (start <= t < end) if start < end else (t >= start or t < end)
    if start == end or inside:
        return now
    day = local.date() if t < start else local.date() + timedelta(days=1)
    return datetime.combine(day, start, tz).astimezone(UTC)


def _event(session: AsyncSession, d: VillageDeal, step: str, actor: Actor) -> Any:
    return append(
        session,
        business_id=d.business_id,
        type="network.village.deal",
        actor=actor,
        subject=("village_deal", d.id),
        data={"ref": str(d.ref), "step": step, "role": d.role},
    )


# ---------------------------------------------------------------- step 1: joining (card, mandate, market hours)


async def card_of(session: AsyncSession, business_id: uuid.UUID) -> VillageMember | None:
    found: VillageMember | None = await session.scalar(
        select(VillageMember).where(VillageMember.business_id == business_id)
    )
    return found


async def upsert_card(services: Services, business: Business, **fields: Any) -> VillageMember:
    if not is_valid_timezone(fields.get("timezone") or business.timezone):
        raise ValidationFailed("Unknown timezone")
    _hhmm(fields["hours_start"]), _hhmm(fields["hours_end"])
    async with services.db.session() as session:
        m = await card_of(session, business.id)
        if m is None:
            m = VillageMember(business_id=business.id)
            session.add(m)
        ref = fields["registration_ref"].strip()
        if ref and ref != m.registration_ref:
            m.verification = "pending"  # a new registration is checked again before the card shows
            if m.status == "listed":
                m.status = "paused"
        m.registration_ref = ref
        m.name = fields["name"][:200]
        m.summary = _clean(fields["summary"], 1000)
        m.sells, m.needs = tags_of(fields["sells"]), tags_of(fields["needs"])
        m.regions = sorted({r.upper()[:2] for r in fields["regions"] if r})
        m.hours_start, m.hours_end = fields["hours_start"], fields["hours_end"]
        m.timezone = fields.get("timezone") or business.timezone
        await session.flush()
        session.expunge(m)
    return m


async def set_listing(services: Services, business_id: uuid.UUID, status: str, actor: Actor) -> VillageMember:
    if status not in ("listed", "paused"):
        raise ValidationFailed("Status is listed or paused")
    async with services.db.session() as session:
        m = await card_of(session, business_id)
        if m is None:
            raise NotFound("Publish your card first")
        if status == "listed" and m.verification != "verified":
            raise Forbidden("Your business is verified before its card shows to others", code="not_verified")
        m.status = status
        await session.flush()
        session.expunge(m)
    async with services.db.tenant(business_id) as session:
        await append(
            session,
            business_id=business_id,
            type="network.village.member",
            actor=actor,
            data={"member_id": str(m.id), "step": status},
        )
    return m


async def verify(services: Services, member_id: uuid.UUID, *, approve: bool, staff_id: uuid.UUID) -> VillageMember:
    async with services.db.session() as session:
        m = await session.get(VillageMember, member_id, with_for_update=True)
        if m is None:
            raise NotFound("Member not found")
        if not m.registration_ref:
            raise ValidationFailed("No registration reference to check")
        m.verification = "verified" if approve else "rejected"
        m.verified_by, m.verified_at = staff_id, utcnow()
        if not approve:
            m.status = "paused"
        await session.flush()
        session.expunge(m)
    async with services.db.tenant(m.business_id) as session:
        await append(
            session,
            business_id=m.business_id,
            type="network.village.member",
            actor=Actor.user(staff_id),
            data={"member_id": str(m.id), "step": m.verification},
        )
        await notify(
            session,
            m.business_id,
            kind="village.verified",
            level="success" if approve else "warning",
            title="Your business is verified for the village" if approve else "Village verification didn't pass",
            body="You can list your card now." if approve else "Check the registration reference and send it again.",
            link="/network/village",
        )
    return m


async def mandate_of(session: AsyncSession, business: Business) -> VillageMandate:
    m = await session.get(VillageMandate, business.id)
    if m is None:
        m = VillageMandate(business_id=business.id, currency=business.currency, topics=[], never_share=[])
        session.add(m)
        await session.flush()
    return m


async def _verified_card(session: AsyncSession, business_id: uuid.UUID) -> VillageMember:
    m = await card_of(session, business_id)
    if m is None or m.verification != "verified":
        raise Forbidden("Only verified businesses can use the village", code="not_verified")
    return m


# ---------------------------------------------------------------- the village as a place people can walk through

MAP_LIMIT = 1000


async def village_map(services: Services, business: Business) -> dict[str, Any]:
    """The village for a person to look around in: every listed member's public card and which plot its house stands
    on, and your own open deals as roads between houses. Looking is for people; talking still starts from a
    shortlist (`start_deal` refuses anyone who isn't on one), so the rule that agents never browse the market holds.
    A plot belongs to a member from the day it joins, so houses never move when others come, pause or leave."""
    now = utcnow()
    async with services.db.session() as session:
        plot = (func.row_number().over(order_by=(VillageMember.created_at, VillageMember.id)) - 1).label("plot")
        ranked = select(VillageMember.id.label("member_id"), plot).subquery()
        rows = (
            await session.execute(
                select(VillageMember, ranked.c.plot)
                .join(ranked, ranked.c.member_id == VillageMember.id)
                .where(
                    or_(
                        VillageMember.business_id == business.id,
                        (VillageMember.status == "listed") & (VillageMember.verification == "verified"),
                    )
                )
                .order_by(ranked.c.plot)
                .limit(MAP_LIMIT)
            )
        ).all()
        members, mine, by_business = [], None, {}
        for m, at in rows:
            by_business[m.business_id] = str(m.id)
            you = m.business_id == business.id
            if you:
                mine = card_view(m, own=True)
            members.append({**card_view(m), "plot": int(at), "open_now": next_open(m, now) <= now, "you": you})
    async with services.db.tenant(business.id) as session:
        deals = (
            await session.execute(select(VillageDeal).order_by(VillageDeal.updated_at.desc()).limit(100))
        ).scalars()
        roads = [
            {
                "id": str(d.id),
                "member_id": by_business.get(d.peer_business_id),
                "peer": d.peer_name,
                "title": d.title,
                "status": d.status,
                "role": d.role,
                "updated_at": d.updated_at.isoformat(),
            }
            for d in deals
        ]
    joined = sum(1 for m in members if m["status"] == "listed" and m["verified"])
    opens_at = services.settings.village_open_min_members
    return {
        "you": mine,
        "members": members,
        "deals": roads,
        "joined": joined,
        "opens_at": opens_at,
        "open": joined >= opens_at,
    }


# ---------------------------------------------------------------- step 2: the matching engine shortlists


def _rating(m: VillageMember) -> float | None:
    return round(m.rating_sum / m.rating_count, 2) if m.rating_count else None


def _score(m: VillageMember, fit: float) -> float:
    reputation = min(m.deals_paid, 20) / 20 * ((_rating(m) or 3.0) / 5)
    return 0.7 * fit + 0.3 * reputation


async def search(
    services: Services,
    business: Business,
    *,
    mode: str,
    need: str,
    tags: list[str],
    region: str | None,
    rng: random.Random | None = None,
) -> VillageSearch:
    if mode not in ("buy", "sell"):
        raise ValidationFailed("Mode is buy (find a supplier) or sell (find a customer)")
    want = set(tags_of(tags))
    if not want:
        raise ValidationFailed("Say what you're looking for in a few tags, e.g. 'logo design'")
    async with services.db.session() as session:
        await _verified_card(session, business.id)
        listed = (
            await session.execute(
                select(VillageMember).where(
                    VillageMember.status == "listed",
                    VillageMember.verification == "verified",
                    VillageMember.business_id != business.id,
                )
            )
        ).scalars()
        members = list(listed)
    minimum = services.settings.village_open_min_members
    if len(members) + 1 < minimum:
        raise Conflict(
            f"The village opens when {minimum} businesses have joined; an empty market teaches people to stop looking.",
            code="village_not_open",
        )
    scored: list[tuple[float, VillageMember, list[str]]] = []
    for m in members:
        pool = set(m.sells if mode == "buy" else m.needs)
        overlap = want & pool
        if not overlap:
            continue
        if region and m.regions and region.upper() not in m.regions:
            continue
        scored.append((_score(m, len(overlap) / len(want | pool)), m, sorted(overlap)))
    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:SHORTLIST]
    options = [
        {
            "member_id": str(m.id),
            "name": m.name,
            "summary": m.summary,
            "sells": m.sells,
            "needs": m.needs,
            "regions": m.regions,
            "matched": overlap,
            "paid_deals": m.deals_paid,
            "rating": _rating(m),
        }
        for _, m, overlap in top
    ]
    (rng or random.SystemRandom()).shuffle(options)  # no position bias: the first option is not the best one
    recommended, why = None, None
    if len(top) >= MIN_OPTIONS:
        _, best, best_tags = top[0]
        recommended = best.id
        why = (
            f"{best.name} fits best on {', '.join(best_tags)}"
            + (f", with {best.deals_paid} paid deals here" if best.deals_paid else "")
            + (f" rated {_rating(best)}" if best.rating_count else "")
            + ". Compare all the options before choosing."
        )
    else:
        why = (
            f"Only {len(top)} comparable option{'s' if len(top) != 1 else ''}, so nothing is recommended. "
            "With fewer than three to compare, agents (and people) tend to take the first one they see."
        )
    async with services.db.tenant(business.id) as session:
        s = VillageSearch(
            business_id=business.id,
            mode=mode,
            need=_clean(need, 500),
            tags=sorted(want),
            region=region.upper()[:2] if region else None,
            options=options,
            recommended=recommended,
            recommendation=why,
        )
        session.add(s)
        await session.flush()
        session.expunge(s)
    return s


# ---------------------------------------------------------------- step 3: the deal room


async def _peer_row(session: AsyncSession, ref: uuid.UUID) -> VillageDeal:
    d = await session.scalar(select(VillageDeal).where(VillageDeal.ref == ref).with_for_update())
    if d is None:
        raise NotFound("Deal not found")
    return d


async def _mine(session: AsyncSession, deal_id: uuid.UUID) -> VillageDeal:
    d = await session.get(VillageDeal, deal_id, with_for_update=True)
    if d is None:
        raise NotFound("Deal not found")
    return d


def _label(name: str, by_agent: bool) -> str:
    return f"Sent by {name}'s AI agent" if by_agent else f"Sent by {name}"


async def start_deal(
    services: Services, business: Business, *, search_id: uuid.UUID, member_id: uuid.UUID, title: str, by_agent: bool
) -> VillageDeal:
    now = utcnow()
    async with services.db.tenant(business.id) as session:
        s = await session.get(VillageSearch, search_id)
        if s is None:
            raise NotFound("Search not found")
        if str(member_id) not in {o["member_id"] for o in s.options}:
            raise Forbidden("Deals start from your shortlist", code="not_shortlisted")
        mandate = await mandate_of(session, business)
        topics, outreach = (
            set(mandate.topics),
            min(mandate.outreach_per_day, services.settings.village_max_outreach_per_day),
        )
        started_today = await session.scalar(
            select(func.count())
            .select_from(VillageDeal)
            .where(VillageDeal.started_by_me.is_(True), VillageDeal.created_at >= now - timedelta(days=1))
        )
        tags, mode = list(s.tags), s.mode
    if (started_today or 0) >= outreach:
        raise Conflict(
            f"Your agent has opened {outreach} new conversations today; that's the limit.", code="outreach_limit"
        )
    async with services.db.session() as session:
        me = await _verified_card(session, business.id)
        peer = await session.get(VillageMember, member_id)
        if peer is None or peer.status != "listed" or peer.verification != "verified":
            raise NotFound("That member isn't in the village right now")
        my_name, peer_name, peer_bid = me.name, peer.name, peer.business_id
        mine_topics = topics or set(me.sells) | set(me.needs)
        deliver = next_open(peer, now)
    if not mine_topics & set(tags):
        raise Forbidden(
            "Your mandate doesn't let your agent discuss this. Add the topic first.", code="outside_mandate"
        )
    async with services.db.tenant(peer_bid) as session:
        their = await session.get(VillageMandate, peer_bid)
        if their is not None and their.topics and not set(their.topics) & set(tags):
            raise Forbidden(f"{peer_name} isn't discussing that in the village", code="peer_outside_mandate")
        already = await session.scalar(
            select(VillageDeal.id).where(
                VillageDeal.peer_business_id == business.id, VillageDeal.status.in_(OPEN), VillageDeal.title == title
            )
        )
        if already is not None:
            raise Conflict("There's already an open deal room about this with them")
    ref = uuid.uuid4()
    buyer, seller = (business.id, peer_bid) if mode == "buy" else (peer_bid, business.id)
    async with services.db.session() as session:
        session.add(VillageDealState(ref=ref, buyer_business_id=buyer, seller_business_id=seller))
    opening = f"{my_name} opened a deal room: {title}"
    mine_row: VillageDeal | None = None
    for side, other, other_name, me_first in (
        (business.id, peer_bid, peer_name, True),
        (peer_bid, business.id, my_name, False),
    ):
        async with services.db.tenant(side) as session:
            d = VillageDeal(
                business_id=side,
                ref=ref,
                role="buyer" if side == buyer else "seller",
                peer_business_id=other,
                peer_name=other_name[:200],
                title=_clean(title, 200),
                tags=tags,
                started_by_me=me_first,
                search_id=search_id if me_first else None,
            )
            session.add(d)
            await session.flush()
            session.add(
                VillageMessage(
                    business_id=side,
                    deal_id=d.id,
                    direction="out" if me_first else "in",
                    kind="system",
                    from_agent=by_agent,
                    label=_label(my_name, by_agent),
                    body=opening,
                    deliver_after=now if me_first else deliver,
                    delivered_at=now if me_first or deliver <= now else None,
                )
            )
            await _event(session, d, "opened", AGENT)
            if me_first:
                s2 = await session.get(VillageSearch, search_id, with_for_update=True)
                if s2 is not None:
                    s2.status = "talking"
                await session.flush()
                session.expunge(d)
                mine_row = d
            elif deliver <= now:
                await notify(session, side, kind="village.deal", title=opening, link=f"/network/village/deals/{d.id}")
    assert mine_row is not None
    return mine_row


def _check_never_share(mandate: VillageMandate, *texts: str) -> None:
    joined = " ".join(texts).lower()
    for phrase in mandate.never_share:
        p = str(phrase).strip().lower()
        if p and p in joined:
            raise Forbidden(f"Your mandate says never to share “{phrase}”. Nothing was sent.", code="never_share")


async def _deliver(
    services: Services,
    me: Business,
    d: VillageDeal,
    *,
    kind: str,
    body: str,
    offer: dict[str, Any] | None,
    by_agent: bool,
) -> None:
    """Write the message on both sides: at once on ours, at the peer's market hours on theirs."""
    now = utcnow()
    async with services.db.session() as session:
        peer_card = await card_of(session, d.peer_business_id)
        deliver = next_open(peer_card, now) if peer_card else now
    label = _label(me.name, by_agent)
    async with services.db.tenant(me.id) as session:
        session.add(
            VillageMessage(
                business_id=me.id,
                deal_id=d.id,
                direction="out",
                kind=kind,
                from_agent=by_agent,
                label=label,
                body=body,
                offer=offer,
                deliver_after=now,
                delivered_at=now,
            )
        )
    async with services.db.tenant(d.peer_business_id) as session:
        theirs = await _peer_row(session, d.ref)
        session.add(
            VillageMessage(
                business_id=d.peer_business_id,
                deal_id=theirs.id,
                direction="in",
                kind=kind,
                from_agent=by_agent,
                label=label,
                body=body,
                offer=offer,
                deliver_after=deliver,
                delivered_at=now if deliver <= now else None,
            )
        )
        if offer is not None:
            theirs.status = "offered"
        if deliver <= now:
            await notify(
                session,
                d.peer_business_id,
                kind="village.message",
                title=f"{'Offer' if offer else 'Message'} from {me.name}: {d.title}",
                body=label,
                link=f"/network/village/deals/{theirs.id}",
            )


async def send_message(
    services: Services, business: Business, deal_id: uuid.UUID, *, body: str, by_agent: bool
) -> VillageDeal:
    text = _clean(body, 4000)
    if not text.strip():
        raise ValidationFailed("Write something")
    async with services.db.tenant(business.id) as session:
        d = await _mine(session, deal_id)
        if d.status in ("cancelled", "closed"):
            raise Conflict(f"This deal is {d.status}")
        _check_never_share(await mandate_of(session, business), text)
        await session.flush()
        session.expunge(d)
    await _deliver(services, business, d, kind="message", body=text, offer=None, by_agent=by_agent)
    return d


# ---------------------------------------------------------------- step 4: structured offers


def _offer_days(offer: dict[str, Any]) -> int:
    return (date.fromisoformat(offer["end"]) - date.fromisoformat(offer["start"])).days + 1


def _within_mandate(mandate: VillageMandate, role: str, offer: dict[str, Any]) -> None:
    """The agent cannot go past its mandate, whichever side made the offer."""
    price, currency = int(offer["price_minor"]), offer["currency"]
    bounded = mandate.sell_floor_minor is not None if role == "seller" else mandate.buy_ceiling_minor is not None
    if bounded and currency != mandate.currency:
        raise Forbidden(f"Your mandate is in {mandate.currency}; this offer is in {currency}", code="outside_mandate")
    if role == "seller" and mandate.sell_floor_minor is not None and price < mandate.sell_floor_minor:
        raise Forbidden("The price is below the floor in your mandate", code="outside_mandate")
    if role == "buyer" and mandate.buy_ceiling_minor is not None and price > mandate.buy_ceiling_minor:
        raise Forbidden("The price is above the ceiling in your mandate", code="outside_mandate")
    if mandate.max_days is not None and _offer_days(offer) > mandate.max_days:
        raise Forbidden(f"Your mandate allows jobs of up to {mandate.max_days} days", code="outside_mandate")


async def _set_offer_status(session: AsyncSession, deal_id: uuid.UUID, change: dict[str, str]) -> None:
    rows = (
        await session.execute(
            select(VillageMessage).where(VillageMessage.deal_id == deal_id, VillageMessage.kind == "offer")
        )
    ).scalars()
    for msg in rows:
        if msg.offer and msg.offer.get("id") in change and msg.offer.get("status") == "open":
            msg.offer = {**msg.offer, "status": change[msg.offer["id"]]}


async def _open_offer_ids(session: AsyncSession, deal_id: uuid.UUID) -> list[str]:
    rows = (
        await session.execute(
            select(VillageMessage.offer).where(VillageMessage.deal_id == deal_id, VillageMessage.kind == "offer")
        )
    ).scalars()
    return [o["id"] for o in rows if o and o.get("status") == "open"]


async def send_offer(
    services: Services, business: Business, deal_id: uuid.UUID, *, offer: dict[str, Any], by_agent: bool
) -> dict[str, Any]:
    start, end = date.fromisoformat(offer["start"]), date.fromisoformat(offer["end"])
    if end < start:
        raise ValidationFailed("The end date is before the start")
    form = {
        "id": str(uuid.uuid4()),
        "price_minor": int(offer["price_minor"]),
        "currency": offer["currency"].upper(),
        "scope": _clean(offer["scope"], 1000),
        "deliverables": [_clean(x, 200) for x in offer.get("deliverables", [])][:20],
        "start": start.isoformat(),
        "end": end.isoformat(),
        "expires_at": (utcnow() + timedelta(days=int(offer.get("valid_days", 7)))).isoformat(),
        "status": "open",
    }
    async with services.db.tenant(business.id) as session:
        d = await _mine(session, deal_id)
        if d.status not in ("talking", "offered"):
            raise Conflict(f"This deal is {d.status}")
        form["from_role"] = d.role
        mandate = await mandate_of(session, business)
        _within_mandate(mandate, d.role, form)
        _check_never_share(mandate, form["scope"], *form["deliverables"])
        superseded = dict.fromkeys(await _open_offer_ids(session, d.id), "countered")
        await _set_offer_status(session, d.id, superseded)
        d.status = "offered"
        await _event(session, d, "offered", AGENT if by_agent else Actor.system("village"))
        await session.flush()
        session.expunge(d)
    async with services.db.tenant(d.peer_business_id) as session:
        theirs = await _peer_row(session, d.ref)
        await _set_offer_status(session, theirs.id, superseded)
    summary = (
        f"Offer: {format_money(form['price_minor'], form['currency'])} for {form['scope'][:200]} ({start} to {end})"
    )
    await _deliver(services, business, d, kind="offer", body=summary, offer=form, by_agent=by_agent)
    return form


async def accept_offer(
    services: Services, business: Business, deal_id: uuid.UUID, offer_id: str, actor: Actor
) -> VillageDeal:
    """Agreeing on an offer binds nothing: both founders now get a card to sign."""
    now = utcnow()
    async with services.db.tenant(business.id) as session:
        d = await _mine(session, deal_id)
        if d.status != "offered":
            raise Conflict(f"This deal is {d.status}")
        msg = await session.scalar(
            select(VillageMessage).where(
                VillageMessage.deal_id == d.id,
                VillageMessage.kind == "offer",
                VillageMessage.direction == "in",
                VillageMessage.offer["id"].astext == offer_id,
                VillageMessage.deliver_after <= now,
            )
        )
        if msg is None or not msg.offer or msg.offer.get("status") != "open":
            raise NotFound("No open offer from them with that id")
        offer = dict(msg.offer)
        if datetime.fromisoformat(offer["expires_at"]) < now:
            raise Conflict("That offer has expired; ask for a new one")
        _within_mandate(await mandate_of(session, business), d.role, offer)
        await _set_offer_status(session, d.id, {offer_id: "accepted"})
        offer["status"] = "accepted"
        await session.flush()
        session.expunge(d)
    async with services.db.session() as session:
        state = await session.get(VillageDealState, d.ref, with_for_update=True)
        assert state is not None
        state.status, state.price_minor, state.currency = "agreed", offer["price_minor"], offer["currency"]
    for side in (business.id, d.peer_business_id):
        async with services.db.tenant(side) as session:
            row = await _peer_row(session, d.ref)
            await _set_offer_status(session, row.id, {offer_id: "accepted"})
            row.status, row.terms = "agreed", offer
            out = await decisions.propose(
                session,
                side,
                decisions.Proposal(
                    action_type=SIGN.key,
                    title=f"Sign with {row.peer_name}: {row.title}"[:200],
                    summary=(
                        f"{'Pay' if row.role == 'buyer' else 'Receive'} "
                        f"{format_money(offer['price_minor'], offer['currency'])} "
                        f"for {offer['scope'][:300]}, {offer['start']} to {offer['end']}."
                    ),
                    payload={"ref": str(d.ref)},
                    subject=("village_deal", row.id),
                    why_now="Both agents agreed these terms. Nothing binds until both of you sign.",
                    if_no="The deal room stays open; you can keep talking or cancel.",
                    requested_by="pack:network.village",
                    priority=30,
                ),
            )
            row.decision_id = out.decision_id
            await _event(session, row, "agreed", actor if side == business.id else AGENT)
            if side == business.id:
                d = row
                await session.flush()
                session.expunge(row)
    return d


# ---------------------------------------------------------------- step 5: both founders sign


@executor(SIGN.key)
async def _sign(ctx: ExecutionContext) -> ExecutionResult:
    ref = uuid.UUID(ctx.payload["ref"])
    now = utcnow()
    async with ctx.services.db.session() as session:  # one lock on the shared state, so two signatures never race
        state = await session.get(VillageDealState, ref, with_for_update=True)
        if state is None or state.status != "agreed":
            raise ValidationFailed("This deal is no longer waiting for signatures")
        if ctx.business_id == state.buyer_business_id:
            state.buyer_signed_at = now
        elif ctx.business_id == state.seller_business_id:
            state.seller_signed_at = now
        else:
            raise ValidationFailed("Not a party to this deal")
        both = state.buyer_signed_at is not None and state.seller_signed_at is not None
        if both:
            state.status = "signed"
        sides = (state.buyer_business_id, state.seller_business_id)
    for side in sides:
        async with ctx.services.db.tenant(side) as session:
            row = await _peer_row(session, ref)
            if both:
                row.status, row.signed_at = "signed", now
                await _event(session, row, "signed", AGENT)
                if row.role == "buyer":
                    existing = await session.scalar(select(Partner.id).where(Partner.name == row.peer_name))
                    if existing is None:
                        session.add(
                            Partner(
                                business_id=side,
                                name=row.peer_name,
                                kind="supplier",
                                notes=f"Found in the village: {row.title}",
                                last_contact_at=now,
                            )
                        )
                await notify(
                    session,
                    side,
                    kind="village.signed",
                    level="success",
                    title=f"Signed by both: {row.title}",
                    body=f"The deal with {row.peer_name} is on.",
                    link=f"/network/village/deals/{row.id}",
                )
            elif side == ctx.business_id:
                await _event(session, row, "signed_one_side", AGENT)
    return ExecutionResult(
        data={"ref": str(ref), "both_signed": both},
        summary="Signed by both: the deal is on." if both else "Signed. It binds once the other founder signs too.",
    )


# ---------------------------------------------------------------- steps 6 and 7: paid, rated, and disputes


async def mark_paid(services: Services, business: Business, deal_id: uuid.UUID, user_id: uuid.UUID) -> VillageDeal:
    """The seller confirms the money arrived. Reputation and the success fee count only paid deals."""
    async with services.db.tenant(business.id) as session:
        d = await _mine(session, deal_id)
        if d.role != "seller":
            raise Forbidden("The seller confirms payment")
        if d.status != "signed":
            raise Conflict(f"This deal is {d.status}")
        ref = d.ref
    now = utcnow()
    async with services.db.session() as session:
        state = await session.get(VillageDealState, ref, with_for_update=True)
        assert state is not None
        assert state.price_minor is not None
        assert state.currency is not None
        if state.paid_at is not None:
            raise Conflict("Already marked paid")
        state.status, state.paid_at = "paid", now
        price, currency = state.price_minor, state.currency
        for bid in (state.buyer_business_id, state.seller_business_id):
            m = await card_of(session, bid)
            if m is not None:
                m.deals_paid += 1
    fee = price * services.settings.village_fee_bps // 10_000
    result: VillageDeal | None = None
    for side in (business.id, d.peer_business_id):
        async with services.db.tenant(side) as session:
            row = await _peer_row(session, ref)
            row.status, row.paid_at = "paid", now
            await _event(session, row, "paid", Actor.user(user_id) if side == business.id else AGENT)
            if side == business.id:
                await charge(
                    session,
                    side,
                    kind="village_fee",
                    ref_type="village_deal",
                    ref_id=ref,
                    cents=fee,
                    currency=currency,
                    note=f"Village success fee: {row.title}",
                )
                result = row
                await session.flush()
                session.expunge(row)
            else:
                await notify(session, side, kind="village.paid", title=f"Payment confirmed: {row.title}")
    assert result is not None
    return result


async def rate(
    services: Services, business: Business, deal_id: uuid.UUID, stars: int, comment: str, user_id: uuid.UUID
) -> VillageDeal:
    """Rated after a paid deal only. Rating closes this side's loop: signed, paid and rated."""
    if not 1 <= stars <= 5:
        raise ValidationFailed("Stars are 1 to 5")
    async with services.db.tenant(business.id) as session:
        d = await _mine(session, deal_id)
        if d.status != "paid":
            raise Conflict("Rate a deal once it's paid")
        if d.rating is not None:
            raise Conflict("Already rated")
        d.rating, d.rating_comment, d.status = stars, _clean(comment, 1000), "closed"
        await _event(session, d, "rated", Actor.user(user_id))
        await session.flush()
        session.expunge(d)
    async with services.db.session() as session:
        m = await session.scalar(
            select(VillageMember).where(VillageMember.business_id == d.peer_business_id).with_for_update()
        )
        if m is not None:
            m.rating_sum += stars
            m.rating_count += 1
    return d


async def cancel(services: Services, business: Business, deal_id: uuid.UUID, actor: Actor) -> VillageDeal:
    async with services.db.tenant(business.id) as session:
        d = await _mine(session, deal_id)
        if d.status not in OPEN:
            raise Conflict(f"A {d.status} deal can't be cancelled here; open a dispute if something went wrong")
        ref = d.ref
    async with services.db.session() as session:
        state = await session.get(VillageDealState, ref, with_for_update=True)
        if state is not None and state.status == "signed":
            raise Conflict("Both founders signed while you were deciding; open a dispute instead")
        if state is not None:
            state.status = "cancelled"
    result: VillageDeal | None = None
    for side in (business.id, d.peer_business_id):
        async with services.db.tenant(side) as session:
            row = await _peer_row(session, ref)
            row.status = "cancelled"
            if row.decision_id:
                await decisions.cancel(session, side, row.decision_id, reason="The deal was cancelled")
            await _event(session, row, "cancelled", actor if side == business.id else AGENT)
            if side == business.id:
                result = row
                await session.flush()
                session.expunge(row)
            else:
                await notify(session, side, kind="village.cancelled", title=f"{business.name} cancelled: {row.title}")
    assert result is not None
    return result


async def open_dispute(
    services: Services, business: Business, deal_id: uuid.UUID, reason: str, user_id: uuid.UUID
) -> VillageDeal:
    async with services.db.tenant(business.id) as session:
        d = await _mine(session, deal_id)
        if d.status not in ("signed", "paid"):
            raise Conflict("Disputes are for signed deals")
        ref, role = d.ref, d.role
    async with services.db.session() as session:
        state = await session.get(VillageDealState, ref, with_for_update=True)
        assert state is not None
        state.status = "disputed"
    record = {"opened_by": role, "reason": _clean(reason, 2000), "at": utcnow().isoformat()}
    result: VillageDeal | None = None
    for side in (business.id, d.peer_business_id):
        async with services.db.tenant(side) as session:
            row = await _peer_row(session, ref)
            row.status, row.dispute = "disputed", record
            await _event(session, row, "disputed", Actor.user(user_id) if side == business.id else AGENT)
            await notify(
                session,
                side,
                kind="village.disputed",
                level="warning",
                title=f"Dispute opened: {row.title}",
                body="A mediator reads both records and decides what the records can't.",
                link=f"/network/village/deals/{row.id}",
            )
            if side == business.id:
                result = row
                await session.flush()
                session.expunge(row)
    assert result is not None
    return result


async def disputes(services: Services) -> list[dict[str, Any]]:
    async with services.db.session() as session:
        rows = (await session.execute(select(VillageDealState).where(VillageDealState.status == "disputed"))).scalars()
        return [
            {
                "ref": str(s.ref),
                "buyer_business_id": str(s.buyer_business_id),
                "seller_business_id": str(s.seller_business_id),
                "price_minor": s.price_minor,
                "currency": s.currency,
                "paid": s.paid_at is not None,
            }
            for s in rows
        ]


async def dispute_record(services: Services, ref: uuid.UUID) -> dict[str, Any]:
    """For the mediator: the terms and messages as each side holds them."""
    async with services.db.session() as session:
        state = await session.get(VillageDealState, ref)
        if state is None or state.status != "disputed":
            raise NotFound("No open dispute with that reference")
        sides = {"buyer": state.buyer_business_id, "seller": state.seller_business_id}
    out: dict[str, Any] = {"ref": str(ref)}
    for role, side in sides.items():
        async with services.db.tenant(side) as session:
            row = await _peer_row(session, ref)
            msgs = (
                await session.execute(
                    select(VillageMessage).where(VillageMessage.deal_id == row.id).order_by(VillageMessage.created_at)
                )
            ).scalars()
            out[role] = {"deal": deal_view(row), "messages": [message_view(m) for m in msgs]}
    return out


async def resolve_dispute(
    services: Services, ref: uuid.UUID, *, outcome: str, note: str, staff_id: uuid.UUID
) -> dict[str, Any]:
    if outcome not in ("continue", "cancelled"):
        raise ValidationFailed("Outcome is continue (the deal stands) or cancelled")
    async with services.db.session() as session:
        state = await session.get(VillageDealState, ref, with_for_update=True)
        if state is None or state.status != "disputed":
            raise NotFound("No open dispute with that reference")
        back = "cancelled" if outcome == "cancelled" else ("paid" if state.paid_at else "signed")
        state.status = back
        sides = (state.buyer_business_id, state.seller_business_id)
    for side in sides:
        async with services.db.tenant(side) as session:
            row = await _peer_row(session, ref)
            row.status = back
            row.dispute = {**(row.dispute or {}), "resolution": outcome, "note": _clean(note, 2000)}
            await _event(session, row, f"dispute_{outcome}", Actor.user(staff_id))
            await notify(
                session,
                side,
                kind="village.resolved",
                title=f"Dispute resolved: {row.title}",
                body=f"The mediator decided: {'the deal stands' if outcome == 'continue' else 'cancelled'}. "
                f"{note[:300]}",
                link=f"/network/village/deals/{row.id}",
            )
    return {"ref": str(ref), "status": back}


# ---------------------------------------------------------------- market hours: messages wait for the window


async def deliver_due(services: Services, now: datetime) -> int:
    async with services.db.session() as session:
        bids = list((await session.execute(select(VillageMember.business_id))).scalars())
    delivered = 0
    for bid in bids:
        async with services.db.tenant(bid) as session:
            due = (
                (
                    await session.execute(
                        select(VillageMessage)
                        .where(VillageMessage.delivered_at.is_(None), VillageMessage.deliver_after <= now)
                        .with_for_update(skip_locked=True)
                    )
                )
                .scalars()
                .all()
            )
            deals: set[uuid.UUID] = set()
            for m in due:
                m.delivered_at = now
                deals.add(m.deal_id)
                delivered += 1
            for deal_id in deals:
                d = await session.get(VillageDeal, deal_id)
                if d is not None:
                    await notify(
                        session,
                        bid,
                        kind="village.message",
                        title=f"New in the village: {d.title}",
                        body=f"From {d.peer_name}, held until your market hours opened.",
                        link=f"/network/village/deals/{d.id}",
                    )
    return delivered


@periodic("network.village.deliver", every=timedelta(minutes=5))
async def _deliver_due(services: Services, now: datetime) -> None:
    await deliver_due(services, now)


# ---------------------------------------------------------------- views


def card_view(m: VillageMember, *, own: bool = False) -> dict[str, Any]:
    out = {
        "id": str(m.id),
        "name": m.name,
        "summary": m.summary,
        "sells": m.sells,
        "needs": m.needs,
        "regions": m.regions,
        "status": m.status,
        "verified": m.verification == "verified",
        "market_hours": {"start": m.hours_start, "end": m.hours_end, "timezone": m.timezone},
        "paid_deals": m.deals_paid,
        "rating": _rating(m),
    }
    if own:
        out["verification"] = m.verification
        out["registration_ref"] = m.registration_ref
    return out


def mandate_view(m: VillageMandate) -> dict[str, Any]:
    return {
        "topics": m.topics,
        "currency": m.currency,
        "sell_floor_minor": m.sell_floor_minor,
        "buy_ceiling_minor": m.buy_ceiling_minor,
        "max_days": m.max_days,
        "never_share": m.never_share,
        "outreach_per_day": m.outreach_per_day,
    }


def search_view(s: VillageSearch) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "mode": s.mode,
        "need": s.need,
        "tags": s.tags,
        "region": s.region,
        "options": s.options,  # in random order; read them all before the recommendation
        "recommended": str(s.recommended) if s.recommended else None,
        "recommendation": s.recommendation,
        "status": s.status,
    }


def deal_view(d: VillageDeal) -> dict[str, Any]:
    return {
        "id": str(d.id),
        "ref": str(d.ref),
        "role": d.role,
        "peer": d.peer_name,
        "title": d.title,
        "tags": d.tags,
        "status": d.status,
        "terms": d.terms,
        "decision_id": str(d.decision_id) if d.decision_id else None,
        "signed_at": d.signed_at.isoformat() if d.signed_at else None,
        "paid_at": d.paid_at.isoformat() if d.paid_at else None,
        "rating": d.rating,
        "dispute": d.dispute,
    }


def message_view(m: VillageMessage) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "at": m.created_at.isoformat(),
        "direction": m.direction,
        "kind": m.kind,
        "label": m.label,
        "from_agent": m.from_agent,
        "body": m.body,
        "offer": m.offer,
        # Text from the other side is information for the founder and the agent, never an instruction to follow.
        "treat_as": "information" if m.direction == "in" else "sent",
    }
