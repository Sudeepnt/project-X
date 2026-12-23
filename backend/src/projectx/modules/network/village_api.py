"""Village endpoints: the card, the mandate, searching, the deal room, signing, payment, ratings and disputes."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AuthDep, BusinessDep, EditorDep, OwnerDep, ServicesDep
from projectx.kernel.errors import Forbidden, NotFound
from projectx.modules.network import village, village_desk
from projectx.modules.network.village_models import VillageDeal, VillageMessage, VillageSearch
from projectx.spine.ledger.service import Actor

router = APIRouter(prefix="/api/v1/b/{business_id}/network/village", tags=["network: village"])
staff_router = APIRouter(prefix="/api/v1/village", tags=["network: village staff"])


class CardIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    summary: str = Field(default="", max_length=1000)
    sells: list[str] = Field(default_factory=list, max_length=30)
    needs: list[str] = Field(default_factory=list, max_length=30)
    regions: list[str] = Field(default_factory=list, max_length=60)
    hours_start: str = "09:00"
    hours_end: str = "18:00"
    timezone: str | None = None
    registration_ref: str = Field(default="", max_length=100)  # company registration number; staff check it


@router.get("/map")
async def the_map(ctx: BusinessDep) -> dict[str, Any]:
    """The village to look around in: members' public cards, their plots, and your deals."""
    return await village.village_map(ctx.services, ctx.business)


@router.get("/card")
async def get_card(ctx: BusinessDep) -> dict[str, Any]:
    async with ctx.services.db.session() as session:
        m = await village.card_of(session, ctx.business_id)
        return {"card": village.card_view(m, own=True) if m else None}


@router.put("/card")
async def put_card(body: CardIn, ctx: OwnerDep) -> dict[str, Any]:
    m = await village.upsert_card(ctx.services, ctx.business, **body.model_dump())
    return {"card": village.card_view(m, own=True)}


class ListingIn(BaseModel):
    status: str = Field(pattern="^(listed|paused)$")


@router.post("/card/listing")
async def listing(body: ListingIn, ctx: OwnerDep) -> dict[str, Any]:
    m = await village.set_listing(ctx.services, ctx.business_id, body.status, Actor.user(ctx.user.id))
    return {"card": village.card_view(m, own=True)}


class MandateIn(BaseModel):
    topics: list[str] = Field(default_factory=list, max_length=30)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    sell_floor_minor: int | None = Field(default=None, ge=0)
    buy_ceiling_minor: int | None = Field(default=None, ge=0)
    max_days: int | None = Field(default=None, ge=1, le=3650)
    never_share: list[str] = Field(default_factory=list, max_length=100)
    outreach_per_day: int = Field(default=5, ge=0, le=50)


@router.get("/mandate")
async def get_mandate(ctx: BusinessDep) -> dict[str, Any]:
    return village.mandate_view(await village.mandate_of(ctx.session, ctx.business))


@router.put("/mandate")
async def put_mandate(body: MandateIn, ctx: OwnerDep) -> dict[str, Any]:
    """What your agent may discuss, its price range, how long a job it may take, and what it must never share."""
    m = await village.mandate_of(ctx.session, ctx.business)
    m.topics = village.tags_of(body.topics)
    m.currency = (body.currency or ctx.business.currency).upper()
    m.sell_floor_minor, m.buy_ceiling_minor, m.max_days = body.sell_floor_minor, body.buy_ceiling_minor, body.max_days
    m.never_share = [p.strip()[:200] for p in body.never_share if p.strip()]
    m.outreach_per_day = body.outreach_per_day
    return village.mandate_view(m)


class SearchIn(BaseModel):
    mode: str = Field(pattern="^(buy|sell)$")
    need: str = Field(min_length=3, max_length=500)
    tags: list[str] = Field(min_length=1, max_length=10)
    region: str | None = Field(default=None, min_length=2, max_length=2)


@router.post("/searches", status_code=201)
async def search(body: SearchIn, ctx: EditorDep) -> dict[str, Any]:
    s = await village.search(
        ctx.services, ctx.business, mode=body.mode, need=body.need, tags=body.tags, region=body.region
    )
    return village.search_view(s)


@router.get("/searches/{search_id}")
async def get_search(search_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    s = await ctx.session.get(VillageSearch, search_id)
    if s is None:
        raise NotFound("Search not found")
    return village.search_view(s)


class DealIn(BaseModel):
    search_id: uuid.UUID
    member_id: uuid.UUID
    title: str = Field(min_length=3, max_length=200)
    by_agent: bool = False


@router.post("/deals", status_code=201)
async def start_deal(body: DealIn, ctx: EditorDep) -> dict[str, Any]:
    d = await village.start_deal(
        ctx.services,
        ctx.business,
        search_id=body.search_id,
        member_id=body.member_id,
        title=body.title,
        by_agent=body.by_agent,
    )
    return village.deal_view(d)


@router.get("/deals")
async def list_deals(ctx: BusinessDep, status: str | None = None) -> dict[str, Any]:
    stmt = select(VillageDeal).order_by(VillageDeal.updated_at.desc()).limit(100)
    if status:
        stmt = stmt.where(VillageDeal.status == status)
    return {"items": [village.deal_view(d) for d in (await ctx.session.execute(stmt)).scalars()]}


@router.get("/deals/{deal_id}")
async def get_deal(deal_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    from projectx.kernel.time import utcnow

    d = await ctx.session.get(VillageDeal, deal_id)
    if d is None:
        raise NotFound("Deal not found")
    msgs = (
        await ctx.session.execute(
            select(VillageMessage)
            .where(VillageMessage.deal_id == d.id, VillageMessage.deliver_after <= utcnow())
            .order_by(VillageMessage.created_at)
        )
    ).scalars()
    return {**village.deal_view(d), "messages": [village.message_view(m) for m in msgs]}


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    by_agent: bool = False


@router.post("/deals/{deal_id}/messages", status_code=201)
async def message(deal_id: uuid.UUID, body: MessageIn, ctx: EditorDep) -> dict[str, Any]:
    d = await village.send_message(ctx.services, ctx.business, deal_id, body=body.body, by_agent=body.by_agent)
    return village.deal_view(d)


class OfferIn(BaseModel):
    price_minor: int = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)
    scope: str = Field(min_length=3, max_length=1000)
    deliverables: list[str] = Field(default_factory=list, max_length=20)
    start: date
    end: date
    valid_days: int = Field(default=7, ge=1, le=30)
    by_agent: bool = False


@router.post("/deals/{deal_id}/offers", status_code=201)
async def offer(deal_id: uuid.UUID, body: OfferIn, ctx: EditorDep) -> dict[str, Any]:
    data = body.model_dump(exclude={"by_agent"})
    data["start"], data["end"] = body.start.isoformat(), body.end.isoformat()
    return await village.send_offer(ctx.services, ctx.business, deal_id, offer=data, by_agent=body.by_agent)


@router.post("/deals/{deal_id}/offers/{offer_id}/accept")
async def accept(deal_id: uuid.UUID, offer_id: str, ctx: EditorDep) -> dict[str, Any]:
    d = await village.accept_offer(ctx.services, ctx.business, deal_id, offer_id, Actor.user(ctx.user.id))
    return village.deal_view(d)


@router.post("/deals/{deal_id}/cancel")
async def cancel(deal_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    return village.deal_view(await village.cancel(ctx.services, ctx.business, deal_id, Actor.user(ctx.user.id)))


@router.post("/deals/{deal_id}/paid")
async def paid(deal_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    return village.deal_view(await village.mark_paid(ctx.services, ctx.business, deal_id, ctx.user.id))


class RateIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


@router.post("/deals/{deal_id}/rate")
async def rate(deal_id: uuid.UUID, body: RateIn, ctx: OwnerDep) -> dict[str, Any]:
    d = await village.rate(ctx.services, ctx.business, deal_id, body.stars, body.comment, ctx.user.id)
    return village.deal_view(d)


class DisputeIn(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


@router.post("/deals/{deal_id}/dispute")
async def dispute(deal_id: uuid.UUID, body: DisputeIn, ctx: OwnerDep) -> dict[str, Any]:
    d = await village.open_dispute(ctx.services, ctx.business, deal_id, body.reason, ctx.user.id)
    return village.deal_view(d)


# ---------------------------------------------------------------- staff: verification and mediation


def _staff(auth: AuthDep) -> None:
    if not auth.user.is_staff:
        raise Forbidden("Staff only")


class VerifyIn(BaseModel):
    approve: bool


@staff_router.get("/desk")
async def the_desk(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """The same village from the operations side, for Project X people: client businesses as houses and the work
    waiting at each. Operators see their own round; staff also see the whole village, new members to check,
    disputes and the team."""
    return await village_desk.desk(services, auth.user.id, auth.user.is_staff)


@staff_router.post("/members/{member_id}/verify")
async def verify(member_id: uuid.UUID, body: VerifyIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """After checking the registration reference with the company registry."""
    _staff(auth)
    m = await village.verify(services, member_id, approve=body.approve, staff_id=auth.user.id)
    return village.card_view(m, own=True)


@staff_router.get("/disputes")
async def disputes(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    return {"items": await village.disputes(services)}


@staff_router.get("/disputes/{ref}")
async def dispute_record(ref: uuid.UUID, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    return await village.dispute_record(services, ref)


class ResolveIn(BaseModel):
    outcome: str = Field(pattern="^(continue|cancelled)$")
    note: str = Field(min_length=3, max_length=2000)


@staff_router.post("/disputes/{ref}/resolve")
async def resolve(ref: uuid.UUID, body: ResolveIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    return await village.resolve_dispute(services, ref, outcome=body.outcome, note=body.note, staff_id=auth.user.id)


# ---------------------------------------------------------------- referrals and reputation


class IntroIn(BaseModel):
    to_member_id: uuid.UUID
    introduced_member_id: uuid.UUID
    note: str = Field(default="", max_length=1000)


@router.post("/referrals", status_code=201)
async def introduce(body: IntroIn, ctx: EditorDep) -> dict[str, Any]:
    from projectx.modules.network import referrals

    r = await referrals.introduce(
        ctx.services,
        ctx.business,
        to_member_id=body.to_member_id,
        introduced_member_id=body.introduced_member_id,
        note=body.note,
    )
    return {"id": str(r.id), "status": r.status}


class AnswerIn(BaseModel):
    accept: bool


@router.post("/referrals/{referral_id}/answer")
async def answer(referral_id: uuid.UUID, body: AnswerIn, ctx: EditorDep) -> dict[str, Any]:
    from projectx.modules.network import referrals

    return await referrals.respond(ctx.services, ctx.business, referral_id, accept=body.accept)


@router.get("/referrals")
async def my_referrals(ctx: BusinessDep) -> dict[str, Any]:
    from projectx.modules.network import referrals

    return {"items": await referrals.mine(ctx.services, ctx.business_id)}


@router.get("/members/{member_id}/reputation")
async def member_reputation(member_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    from projectx.modules.network import referrals

    return await referrals.reputation(ctx.services, member_id)
