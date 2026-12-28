"""Spine endpoints scoped to one business: the decision queue, notifications, the ledger,
policy and autonomy settings, usage and compute, and the cockpit's morning view."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, func, select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import Forbidden, NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.spine.bench import review
from projectx.spine.billing.plans import PLAN_ORDER, PLANS, STOCK_METRICS, current_counts, entitlements, usage
from projectx.spine.calendar.service import next_meeting
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.pictures import with_pictures
from projectx.spine.gateway.models import ModelCall
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.ledger.service import Actor, append, verify_chain
from projectx.spine.modules import modules
from projectx.spine.notifications.models import Notification
from projectx.spine.notifications.service import feed, mark_read, notification_view, theirs
from projectx.spine.policy import autonomy
from projectx.spine.policy.actions import all_actions, asks_for, get_action, yes_words
from projectx.spine.policy.levels import Level
from projectx.spine.policy.service import APPROVAL_MODES, get_policy, policy_view, spent_today_minor
from projectx.spine.tenancy import areas
from projectx.spine.tenancy.service import role_at_least

router = APIRouter(prefix="/api/v1/b/{business_id}", tags=["spine"])
public_router = APIRouter(prefix="/api/v1", tags=["public"])


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def own_decisions(ctx: BusinessDep) -> list[ColumnElement[bool]]:
    """A member limited to some departments sees and answers only those departments' decisions, and only the owner and
    admins those that say what people are paid."""
    own: list[ColumnElement[bool]] = []
    if ctx.areas:
        own.append(Decision.action_type.in_(areas.action_types(ctx.areas)))
    if not role_at_least(ctx.role, "admin"):
        own.append(Decision.action_type.not_in(areas.pay_actions()))
    return own


async def _their_decision(ctx: BusinessDep, decision_id: uuid.UUID) -> Decision:
    d = await ctx.session.get(Decision, decision_id)
    if d is None or not areas.may_decide(ctx.areas, d.action_type, ctx.role):
        raise NotFound("Decision not found")
    return d


def decision_view(
    d: Decision, reviewed: dict[str, Any] | None = None, choices: dict[str, Any] | None = None
) -> dict[str, Any]:
    """`reviewed`: who has the card, or that our people answered it (`review.standing`). `choices`: what the three
    choices of who reviews it say (`review.choices_for`); none when only the business itself can answer."""
    return {
        "id": str(d.id),
        "action_type": d.action_type,
        "kind": d.kind,
        "status": d.status,
        "level": Level(d.level).slug,
        "level_label": Level(d.level).label,
        "title": d.title,
        "summary": d.summary,
        "why_now": d.why_now,
        "forecast": d.forecast,
        "cost_minor": d.cost_minor,
        "currency": d.currency,
        "if_no": d.if_no,
        "undo": d.undo,
        "payload": d.payload,
        "preview": d.preview,
        "options": d.options,
        "yes": yes_words(d.action_type) if d.kind == "approval" else None,
        "plain": decisions.plain(d),
        "asks": [
            {"key": a.key, "label": a.label, "kind": a.kind}
            for a in (asks_for(d.action_type, d.payload) if d.kind == "manual_task" else ())
        ],
        "reasons": d.reasons,
        "subject_type": d.subject_type,
        "subject_id": str(d.subject_id) if d.subject_id else None,
        "priority": d.priority,
        "expires_at": _iso(d.expires_at),
        "requested_by": d.requested_by,
        "decided_by": str(d.decided_by) if d.decided_by else None,
        "decided_at": _iso(d.decided_at),
        "reason_code": d.reason_code,
        "note": d.note,
        "edited": d.edited,
        "chosen_option": d.chosen_option,
        "executed_at": _iso(d.executed_at),
        "result": d.result,
        "can_undo": d.status == "executed" and bool(d.undo_payload),
        "first_approved_by": str(d.first_approved_by) if d.first_approved_by else None,
        "first_approved_at": d.first_approved_at.isoformat() if d.first_approved_at else None,
        "created_at": _iso(d.created_at),
        "wanted_by": _iso(d.wanted_by),
        "review": reviewed,
        "choices": choices,
    }


async def decision_views(ctx: BusinessDep, cards: list[Decision]) -> list[dict[str, Any]]:
    """Cards as a list shows them: who has each, and the three choices, so that each is one press right there."""
    who_has = await review.standing(ctx.session, ctx.business_id, [d.id for d in cards])
    choices = await review.choices_for(
        ctx.session,
        ctx.services.settings,
        ctx.business_id,
        cards,
        whole=_whole(ctx),
        admin=role_at_least(ctx.role, "admin"),
    )
    return [decision_view(d, who_has.get(d.id), choices.get(d.id)) for d in cards]


def _whole(ctx: BusinessDep) -> bool:
    """They may spend the business's money and set rules for all of it."""
    return not ctx.areas and role_at_least(ctx.role, "editor")


# ---------------------------------------------------------------- decisions

MANY = 100  # cards asked for by their ids at once


@router.get("/decisions")
async def list_decisions(
    ctx: BusinessDep,
    status: str | None = None,
    kind: str | None = None,
    who: Literal["you", "projectx"] | None = None,
    ids: str | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """`who`: only what waits for the business itself, or only what the Project X team has. `ids`: these cards, whole,
    as one at a time would give them (a page that shows many asks once)."""
    n = clamp_limit(limit)
    stmt = select(Decision).where(Decision.business_id == ctx.business_id, *own_decisions(ctx))
    if ids is not None:
        try:
            wanted = {uuid.UUID(i) for i in ids.split(",")[:MANY]}
        except ValueError as e:
            raise ValidationFailed("Give the cards by their ids") from e
        found = list((await ctx.session.scalars(stmt.where(Decision.id.in_(wanted)))).all())
        whole = [
            {**v, "preview": with_pictures(v["preview"], ctx.services.blobs)} for v in await decision_views(ctx, found)
        ]
        return {"items": whole, "next_cursor": None}
    if status == "closed":
        stmt = stmt.where(Decision.status != "pending")
    elif status:
        stmt = stmt.where(Decision.status.in_(status.split(",")))
    if kind:
        stmt = stmt.where(Decision.kind.in_(kind.split(",")))
    if who:
        stmt = stmt.where(review.with_us() if who == "projectx" else ~review.with_us())
    if cursor:
        ts, last_id = decode_cursor(cursor)
        after = (Decision.created_at < ts) | ((Decision.created_at == ts) & (Decision.id < last_id))
        if status == "pending":  # the most urgent first, so the place in the list starts with how urgent it is
            last = await ctx.session.scalar(select(Decision.priority).where(Decision.id == last_id))
            if last is not None:
                after = (Decision.priority > last) | ((Decision.priority == last) & after)
        stmt = stmt.where(after)
    if status == "pending":
        stmt = stmt.order_by(Decision.priority, Decision.created_at.desc(), Decision.id.desc())
    else:
        stmt = stmt.order_by(Decision.created_at.desc(), Decision.id.desc())
    rows = list((await ctx.session.execute(stmt.limit(n + 1))).scalars())
    next_cursor = encode_cursor(rows[n - 1].created_at, rows[n - 1].id) if len(rows) > n else None
    return {"items": await decision_views(ctx, rows[:n]), "next_cursor": next_cursor}


@router.get("/decisions/count")
async def count_decisions(ctx: BusinessDep) -> dict[str, int]:
    """How many wait for the business, for the badge on every page, and how many the Project X team has."""
    return await _counts(ctx)


@router.get("/decisions/terms")
async def sending_terms(ctx: BusinessDep) -> dict[str, Any]:
    """What sending work to the Project X team costs, whether the plan or the help balance covers it, and how many
    could go now."""
    return await review.terms(
        ctx.session,
        ctx.services.settings,
        ctx.business_id,
        whole=_whole(ctx),
        admin=role_at_least(ctx.role, "admin"),
        hidden=_not_theirs(ctx),
    )


def _not_theirs(ctx: BusinessDep) -> frozenset[str] | set[str]:
    """What people are paid is for the owner and admins: nobody else sends it, or learns that it waits."""
    return set() if role_at_least(ctx.role, "admin") else set(areas.pay_actions())


async def _counts(ctx: BusinessDep) -> dict[str, int]:
    row = (
        await ctx.session.execute(
            select(func.count().filter(~review.with_us()), func.count().filter(review.with_us()))
            .select_from(Decision)
            .where(Decision.business_id == ctx.business_id, Decision.status == "pending", *own_decisions(ctx))
        )
    ).one()
    return {"pending": int(row[0]), "with_projectx": int(row[1])}


@router.get("/decisions/reasons")
async def reject_reasons(ctx: BusinessDep) -> list[dict[str, str]]:
    return [{"code": k, "label": v} for k, v in decisions.REJECT_REASONS.items()]


@router.get("/decisions/{decision_id}")
async def get_decision(decision_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    d = await _their_decision(ctx, decision_id)
    (view,) = await decision_views(ctx, [d])
    return {**view, "preview": with_pictures(view["preview"], ctx.services.blobs)}


class ReviewIn(BaseModel):
    to: Literal["me", "projectx"]
    always: bool = False  # and from now on, this kind of work by itself
    everything: bool = False  # with `always`: every kind of work, not only this one
    waiting_too: bool = False  # with `always`: also the ones that wait now
    when_paid: bool = False  # the balance is empty and they are adding to it: it goes as soon as the money is in


@router.post("/decisions/{decision_id}/review")
async def choose_reviewer(decision_id: uuid.UUID, body: ReviewIn, ctx: EditorDep) -> dict[str, Any]:
    """Review it myself, send it to the Project X team, or always send this kind there. The plan's checks pay,
    then the help balance."""
    d = await _their_decision(ctx, decision_id)
    _may_send(ctx, body.always)
    out = await review.send(
        ctx.session,
        ctx.services.settings,
        ctx.business_id,
        d,
        ctx.user.id,
        to=body.to,
        always=body.always,
        everything=body.everything,
        waiting_too=body.waiting_too,
        when_paid=body.when_paid,
    )
    return {**out.view(), "decision": (await decision_views(ctx, [d]))[0]}


def _may_send(ctx: BusinessDep, for_good: bool) -> None:
    if ctx.areas:  # it spends the business's money and sets rules for all of it
        raise Forbidden("Ask someone who runs the whole business to send this to the Project X team")
    if for_good:
        ctx.require("admin")  # a standing choice is a setting


class SendAllIn(BaseModel):
    always: bool = False  # and everything from now on
    when_paid: bool = False


@router.post("/decisions/send")
async def send_all_decisions(body: SendAllIn, ctx: EditorDep) -> dict[str, Any]:
    """Everything that waits goes to the Project X team in one press; with `always`, everything from now on too."""
    _may_send(ctx, body.always)
    out = await review.send_all(
        ctx.session,
        ctx.services.settings,
        ctx.business_id,
        ctx.user.id,
        always=body.always,
        when_paid=body.when_paid,
        hidden=_not_theirs(ctx),
    )
    return out.view()


class RuleBefore(BaseModel):
    scope: str = Field(min_length=1, max_length=100)
    to: Literal["founder", "team", "projectx"]
    assignee_id: uuid.UUID | None = None


class TakeBackIn(BaseModel):
    """The `undo` that sending answered with."""

    ids: list[uuid.UUID] = Field(default_factory=list, max_length=review.AT_ONCE + 1)
    scope: str | None = Field(default=None, max_length=100)
    before: list[RuleBefore] = Field(default_factory=list, max_length=200)


@router.post("/decisions/take-back")
async def take_decisions_back(body: TakeBackIn, ctx: EditorDep) -> dict[str, int]:
    """Undo a press: the cards come back, and the standing choices are what they were before it."""
    _may_send(ctx, body.scope is not None)
    back = await review.take_back(
        ctx.session,
        ctx.business_id,
        ctx.user.id,
        body.ids,
        scope=body.scope,
        before=[r.model_dump() for r in body.before],
    )
    return {"back": back}


class ApproveIn(BaseModel):
    payload_patch: dict[str, Any] | None = None
    option: str | None = None
    note: str | None = Field(default=None, max_length=2000)
    result: dict[str, Any] | None = None


class RejectIn(BaseModel):
    reason_code: str
    note: str | None = Field(default=None, max_length=2000)


@router.post("/decisions/{decision_id}/approve")
async def approve_decision(decision_id: uuid.UUID, body: ApproveIn, ctx: EditorDep) -> dict[str, Any]:
    await _their_decision(ctx, decision_id)
    d = await decisions.approve(
        ctx.session,
        ctx.business_id,
        decision_id,
        ctx.user.id,
        payload_patch=body.payload_patch,
        option=body.option,
        note=body.note,
        result=body.result,
    )
    return decision_view(d)


@router.post("/decisions/{decision_id}/reject")
async def reject_decision(decision_id: uuid.UUID, body: RejectIn, ctx: EditorDep) -> dict[str, Any]:
    await _their_decision(ctx, decision_id)
    d = await decisions.reject(
        ctx.session, ctx.business_id, decision_id, ctx.user.id, reason_code=body.reason_code, note=body.note
    )
    return decision_view(d)


@router.post("/decisions/{decision_id}/undo")
async def undo_decision(decision_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    await _their_decision(ctx, decision_id)
    d = await decisions.request_undo(ctx.session, ctx.business_id, decision_id, ctx.user.id)
    return decision_view(d)


# ---------------------------------------------------------------- notifications


@router.get("/notifications")
async def notifications(ctx: BusinessDep, unread: bool = False, limit: int = 50) -> dict[str, Any]:
    items = await feed(
        ctx.session, ctx.business_id, ctx.user.id, unread_only=unread, limit=clamp_limit(limit), areas=ctx.areas
    )
    unread_count = await ctx.session.scalar(
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.business_id == ctx.business_id,
            Notification.read_at.is_(None),
            theirs(ctx.user.id, ctx.areas),
        )
    )
    return {"items": [notification_view(n) for n in items], "unread": int(unread_count or 0)}


class ReadIn(BaseModel):
    ids: list[uuid.UUID] | None = None


@router.post("/notifications/read")
async def read_notifications(body: ReadIn, ctx: BusinessDep) -> dict[str, int]:
    return {"marked": await mark_read(ctx.session, ctx.business_id, ctx.user.id, body.ids, areas=ctx.areas)}


# ---------------------------------------------------------------- ledger


@router.get("/ledger")
async def ledger(
    ctx: BusinessDep,
    type: str | None = None,
    subject_type: str | None = None,
    subject_id: uuid.UUID | None = None,
    before_seq: int | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    n = clamp_limit(limit)
    stmt = select(LedgerEvent).where(LedgerEvent.business_id == ctx.business_id)
    if type:
        stmt = stmt.where(LedgerEvent.type.startswith(type.rstrip("*")))
    if subject_type:
        stmt = stmt.where(LedgerEvent.subject_type == subject_type)
    if subject_id:
        stmt = stmt.where(LedgerEvent.subject_id == subject_id)
    if before_seq:
        stmt = stmt.where(LedgerEvent.seq < before_seq)
    rows = list((await ctx.session.execute(stmt.order_by(LedgerEvent.seq.desc()).limit(n + 1))).scalars())
    items = [
        {
            "seq": e.seq,
            "type": e.type,
            "occurred_at": e.occurred_at.isoformat(),
            "actor_type": e.actor_type,
            "actor_id": e.actor_id,
            "subject_type": e.subject_type,
            "subject_id": str(e.subject_id) if e.subject_id else None,
            "data": e.data,
            "hash": e.hash.hex()[:16],
        }
        for e in rows[:n]
    ]
    return {"items": items, "next_before_seq": rows[n - 1].seq if len(rows) > n else None}


@router.get("/ledger/verify")
async def ledger_verify(ctx: BusinessDep, everything: bool = False) -> dict[str, Any]:
    """From where the last check ended; `everything=true` starts at the first event again."""
    report = await verify_chain(ctx.session, ctx.business_id, from_start=everything)
    return {
        "ok": report.ok,
        "checked": report.checked,
        "from_seq": report.from_seq,
        "head_seq": report.head_seq,
        "first_broken_seq": report.first_broken_seq,
        "problem": report.problem,
    }


# ---------------------------------------------------------------- policy and autonomy


class PolicyPatch(BaseModel):
    per_action_limit_minor: int | None = Field(default=None, ge=0)
    per_day_limit_minor: int | None = Field(default=None, ge=0)
    approval_mode: Literal["approve_all", "approve_new", "auto"] | None = None
    promotion_threshold: int | None = Field(default=None, ge=5, le=500)
    level_caps: dict[str, str] | None = None
    second_approval_over_minor: int | None = Field(default=None, ge=0)  # send null to switch it off


@router.get("/policy")
async def get_policy_settings(ctx: BusinessDep) -> dict[str, Any]:
    policy = await get_policy(ctx.session, ctx.business_id)
    return {
        **policy_view(policy),
        "spent_today_minor": await spent_today_minor(ctx.session, ctx.business_id),
        "approval_modes": list(APPROVAL_MODES),
    }


@router.patch("/policy")
async def update_policy(body: PolicyPatch, ctx: OwnerDep) -> dict[str, Any]:
    policy = await get_policy(ctx.session, ctx.business_id)
    data = body.model_dump(exclude_unset=True)
    if "level_caps" in data and data["level_caps"] is not None:
        caps: dict[str, str] = {}
        for action_type, slug in data["level_caps"].items():
            if get_action(action_type) is None:
                raise ValidationFailed(f"Unknown action {action_type}")
            Level.from_slug(slug)
            caps[action_type] = slug
        data["level_caps"] = caps
    if data.get("second_approval_over_minor") is not None:
        from projectx.spine.tenancy.models import ROLE_RANK, Membership

        roles = (
            await ctx.session.execute(select(Membership.role).where(Membership.business_id == ctx.business_id))
        ).scalars()
        approvers = sum(1 for r in roles if ROLE_RANK.get(r, 0) >= ROLE_RANK["editor"])
        if approvers < 2:
            raise ValidationFailed(
                "Two-person approval needs a second person who can approve. Invite them first.",
                code="needs_second_member",
            )
    for key, value in data.items():
        setattr(policy, key, value)
    if data:
        await append(
            ctx.session,
            business_id=ctx.business_id,
            type="spine.policy.updated",
            actor=Actor.user(ctx.user.id),
            data={"fields": sorted(data)},
        )
    return policy_view(policy)


@router.get("/autonomy")
async def autonomy_overview(ctx: BusinessDep) -> list[dict[str, Any]]:
    policy = await get_policy(ctx.session, ctx.business_id)
    out = []
    for action in all_actions():
        state = await autonomy.get_state(ctx.session, ctx.business_id, action)
        out.append(
            {
                "action_type": action.key,
                "module": action.module,
                "title": action.title,
                "description": action.description,
                "level": Level(state.level).slug,
                "level_label": Level(state.level).label,
                "max_level": action.max_level.slug,
                "one_way_door": action.one_way_door,
                "moves_money": action.moves_money,
                "public": action.public,
                "clean_streak": state.clean_streak,
                "threshold": policy.promotion_threshold,
                "total_runs": state.total_runs,
                "total_edits": state.total_edits,
                "total_rejections": state.total_rejections,
                "total_reversals": state.total_reversals,
                "promotion_pending": state.promotion_pending,
                "cap": policy.level_caps.get(action.key),
            }
        )
    return out


class LevelIn(BaseModel):
    level: Literal["never", "draft", "ask_first", "run_and_tell", "run"]


@router.put("/autonomy/{action_type}")
async def set_autonomy(action_type: str, body: LevelIn, ctx: OwnerDep) -> dict[str, Any]:
    if get_action(action_type) is None:
        raise NotFound("Unknown action")
    level = await autonomy.change_level(
        ctx.session,
        ctx.business_id,
        action_type,
        to=Level.from_slug(body.level),
        reason="set by founder",
        actor=Actor.user(ctx.user.id),
    )
    return {"action_type": action_type, "level": level.slug}


# ---------------------------------------------------------------- usage and compute


@router.get("/usage")
async def usage_overview(ctx: BusinessDep) -> dict[str, Any]:
    plan = entitlements(ctx.business)
    live = await current_counts(ctx.session, ctx.business_id)
    metrics = {
        metric: {
            "used": live.get(metric, 0)
            if metric in STOCK_METRICS
            else await usage(ctx.session, ctx.business_id, metric),
            "limit": limit,
        }
        for metric, limit in plan.limits.items()
        if metric != "ai_daily_cents"
    }
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    spent_today = int(
        await ctx.session.scalar(
            select(func.coalesce(func.sum(ModelCall.cost_micro_usd), 0)).where(
                ModelCall.business_id == ctx.business_id, ModelCall.created_at >= start
            )
        )
        or 0
    )
    from projectx.spine.gateway.review import costliest

    week = await costliest(ctx.session, ctx.business_id, start - timedelta(days=7))
    by_rung = await ctx.session.execute(
        select(ModelCall.rung, func.count())
        .where(
            ModelCall.business_id == ctx.business_id,
            ModelCall.created_at >= start - timedelta(days=7),
            ModelCall.status == "ok",
        )
        .group_by(ModelCall.rung)
    )
    cap_cents = plan.limits.get("ai_daily_cents")
    return {
        "plan": {"key": plan.key, "name": plan.name, "price_usd_month": plan.price_usd_month},
        "metrics": metrics,
        "compute": {
            "spent_today_micro_usd": spent_today,
            "cap_micro_usd": int(cap_cents) * 10_000 if cap_cents is not None else None,
            "costliest_tasks": week,  # each with its rungs, failed checks and what to push down next
            "steps_by_rung": dict(by_rung.tuples().all()),  # "own": answered by our own small models
        },
        "models": ctx.services.gateway.describe(),
    }


# ---------------------------------------------------------------- cockpit


@router.get("/cockpit")
async def cockpit(ctx: BusinessDep) -> dict[str, Any]:
    from projectx.kernel.time import utcnow
    from projectx.spine.brain import steer

    price = float(entitlements(ctx.business).price_usd_month)
    numbers: dict[str, Any] = {}
    briefing: list[dict[str, Any]] = []
    for module in modules():
        if ctx.areas and areas.OF_ADDRESS.get(module.key) not in ctx.areas:
            continue
        if module.numbers is not None:
            numbers.update(await module.numbers(ctx.session, ctx.business_id))
        if module.briefing is not None:
            for item in await module.briefing(ctx.session, ctx.business_id):
                briefing.append(
                    {
                        "module": module.key,
                        "kind": item.kind,
                        "title": item.title,
                        "body": item.body,
                        "level": item.level,
                        "link": item.link,
                        "data": item.data,
                    }
                )
    pending = list(
        (
            await ctx.session.execute(
                select(Decision)
                .where(
                    Decision.business_id == ctx.business_id,
                    Decision.status == "pending",
                    ~review.with_us(),
                    *own_decisions(ctx),
                )
                .order_by(Decision.priority, Decision.created_at.desc())
                .limit(8)
            )
        ).scalars()
    )
    counts = await _counts(ctx)
    return {
        "business": {
            "id": str(ctx.business_id),
            "name": ctx.business.name,
            "timezone": ctx.business.timezone,
            "currency": ctx.business.currency,
            "practice_mode": ctx.business.practice_mode,
        },
        "user": {"name": ctx.user.name},
        # One screen: the three numbers, the inputs behind them, the briefing and one queue of decisions.
        # (The whole-business numbers are for people who see the whole business.)
        "three_numbers": None if ctx.areas else steer.three_numbers(numbers),
        "inputs": None if ctx.areas else await steer.inputs(ctx.session, ctx.business_id, price, utcnow()),
        "areas": ctx.areas,
        "numbers": areas.without_pay(numbers, ctx.role),  # the departments' detail, for drilling in
        "briefing": briefing,
        "next_meeting": await next_meeting(ctx.session, ctx.business),
        "decisions": {
            "count": counts["pending"],
            "with_projectx": counts["with_projectx"],  # they review these, so nothing here waits for the business
            "items": await decision_views(ctx, pending),
        },
    }


# ---------------------------------------------------------------- public: plans


@public_router.get("/plans")
async def plans() -> list[dict[str, Any]]:
    return [
        {
            "key": p.key,
            "name": p.name,
            "tagline": p.tagline,
            "price_usd_month": p.price_usd_month,
            "limits": p.limits,
            "features": sorted(p.features),
            "ad_spend_share_bps": p.ad_spend_share_bps,
            "highlights": list(p.highlights),
        }
        for p in (PLANS[k] for k in PLAN_ORDER)
    ]


@router.get("/export")
async def export_everything(ctx: OwnerDep) -> Response:
    """Everything the business has on the platform, in one zip: leave any time, with all of it."""
    from projectx.spine.export import build

    name, data = await build(ctx.services, ctx.business_id, Actor.user(ctx.user.id))
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )


class PracticeIn(BaseModel):
    level: float = Field(ge=0, le=0.3)
    seed: int = 0


@router.put("/practice")
async def practice_level(body: PracticeIn, ctx: OwnerDep) -> dict[str, Any]:
    """In a practice company: inject failures at 5, 8, 15 or 30% (0 stops). Breaks the data once, at that rate."""
    from projectx.spine import practice
    from projectx.spine.tenancy.models import Business

    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    broken = await practice.set_level(ctx.session, business, body.level, seed=body.seed)
    return {"level": body.level, "broken": broken}


@router.get("/practice/gate")
async def practice_gate(ctx: BusinessDep) -> dict[str, Any]:
    """The stage 0 gate, read from the records: every action logged, sorted into a level, recorded when run,
    one-way doors only with a person's yes, and every reversible action undoable."""
    from projectx.spine import practice

    return await practice.gate(ctx.session, ctx.business)


# ---------------------------------------------------------------- three ways to get anything done


@router.get("/ways")
async def all_ways(ctx: BusinessDep) -> dict[str, Any]:
    """Every job, each with its free way (always the default), an advanced way and a human way where they exist."""
    from projectx.spine import ways

    style = ways.style_of(ctx.business)
    return {
        "money_style": style,
        "styles": list(ways.STYLES),
        "items": [ways.job_view(j, style) for j in ways.JOBS.values()],
    }


@router.get("/ways/{job}")
async def one_way(job: str, ctx: BusinessDep) -> dict[str, Any]:
    from projectx.spine import ways

    found = ways.JOBS.get(job)
    if found is None:
        raise NotFound(f"Unknown job {job!r}")
    return ways.job_view(found, ways.style_of(ctx.business))


class MoneyIn(BaseModel):
    style: str = Field(pattern="^(save|balanced|best)$")


@router.put("/money-style")
async def money_style(body: MoneyIn, ctx: OwnerDep) -> dict[str, Any]:
    """save: only free ways are suggested. balanced: the advanced way is suggested where it clearly helps.
    best: the advanced way is suggested. Free stays the default either way, and nothing paid starts on its own."""
    from projectx.spine.tenancy.models import Business

    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "money": {"style": body.style}}
    return {"money_style": body.style}
