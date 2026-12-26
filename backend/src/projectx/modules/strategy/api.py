"""Strategy endpoints: the company overview, objectives and reviews."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import BusinessContext, BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import today_in
from projectx.modules.strategy import ask as asking
from projectx.modules.strategy import measures
from projectx.modules.strategy import service as strategy
from projectx.modules.strategy import simulation as sim
from projectx.modules.strategy.models import Objective, Review, SimulationRun
from projectx.spine.tenancy.areas import without_pay

router = APIRouter(prefix="/api/v1/b/{business_id}/strategy", tags=["strategy"])


class ObjectiveIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    metric: str = Field(pattern=r"^[a-z_]+(\.[a-z0-9_]+){1,3}$", max_length=80)  # its path: ops.delivery.on_time_rate
    target: float
    direction: str = Field(default="up", pattern="^(up|down)$")
    due_date: date


class ObjectivePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    target: float | None = None
    direction: str | None = Field(default=None, pattern="^(up|down)$")
    due_date: date | None = None


def _not_past(day: date, ctx: BusinessContext) -> None:
    if day < today_in(ctx.business.timezone):
        raise ValidationFailed("Pick a date that is still to come", extra={"field": "due_date"})


@router.get("/lookup/{record_id}")
async def lookup(record_id: uuid.UUID, ctx: BusinessDep) -> dict[str, str]:
    """What an id is, so one address opens any record this area keeps."""
    from projectx.modules.strategy.models import DemandCheck, RiskEntry
    from projectx.modules.strategy.steering import BoardPack

    kinds: tuple[tuple[str, Any], ...] = (
        ("objective", Objective),
        ("risk", RiskEntry),
        ("demand_check", DemandCheck),
        ("board_pack", BoardPack),
    )
    for kind, model in kinds:
        if await ctx.session.get(model, record_id) is not None:
            return {"id": str(record_id), "kind": kind}
    raise NotFound("Record not found")


def _no_pay(items: list[dict[str, Any]], role: str) -> list[dict[str, Any]]:
    """Numbers and targets about what the team is paid are for the owner and admins, as everywhere else."""
    return [i for i in items if without_pay({str(i["metric"]).rsplit(".", 1)[-1]: 1}, role)]


def _numbers(numbers: dict[str, Any], role: str) -> dict[str, Any]:
    return {k: without_pay(v, role) if isinstance(v, dict) else v for k, v in numbers.items()}


@router.get("/overview")
async def overview(ctx: BusinessDep) -> dict[str, Any]:
    out = await strategy.overview(ctx.session, ctx.business)
    return {
        **out,
        "numbers": _numbers(out["numbers"], ctx.role),
        "objectives": _no_pay(out["objectives"], ctx.role),
    }


@router.get("/measures")
async def list_measures(ctx: BusinessDep) -> dict[str, Any]:
    """The numbers a target can be set on, in plain words, with where each stands now."""
    numbers = await strategy.company_numbers(ctx.session, ctx.business_id)
    return {"currency": ctx.business.currency, "items": _no_pay(measures.catalogue(numbers), ctx.role)}


@router.get("/objectives")
async def list_objectives(ctx: BusinessDep) -> dict[str, Any]:
    """Every target that was not dropped, also the ones reached or missed (the overview holds only running ones)."""
    items = await strategy.targets(ctx.session, ctx.business)
    return {"currency": ctx.business.currency, "items": _no_pay(items, ctx.role)}


@router.post("/objectives", status_code=201)
async def add_objective(body: ObjectiveIn, ctx: OwnerDep) -> dict[str, Any]:
    numbers = await strategy.company_numbers(ctx.session, ctx.business_id)
    start = strategy.metric_value(numbers, body.metric)
    if body.metric.split(".")[0] not in numbers:
        raise ValidationFailed(f"No department reports {body.metric}; pick one from the overview")
    if not measures.reported(numbers, body.metric):
        raise ValidationFailed("That number isn't reported, so it can't be tracked. Pick one from the list.")
    _not_past(body.due_date, ctx)
    o = Objective(business_id=ctx.business_id, start_value=start, last_value=start, **body.model_dump())
    ctx.session.add(o)
    await ctx.session.flush()
    return strategy.objective_view(o)


@router.patch("/objectives/{objective_id}")
async def change_objective(objective_id: uuid.UUID, body: ObjectivePatch, ctx: OwnerDep) -> dict[str, Any]:
    """Change the words, the target or the date. A target that was reached or missed runs again when its aim or its
    date changes."""
    o = await ctx.session.get(Objective, objective_id, with_for_update=True)
    if o is None or o.status == "dropped":
        raise NotFound("Objective not found")
    changes = body.model_dump(exclude_none=True)
    aims = {k: v for k, v in changes.items() if k != "title" and v != getattr(o, k)}
    if "due_date" in aims:
        _not_past(aims["due_date"], ctx)
    for key, value in changes.items():
        setattr(o, key, value)
    if aims and o.status != "active":
        if "due_date" not in aims:
            _not_past(o.due_date, ctx)
        o.status = "active"
    return strategy.objective_view(o)


@router.delete("/objectives/{objective_id}", status_code=204)
async def drop_objective(objective_id: uuid.UUID, ctx: OwnerDep) -> None:
    o = await ctx.session.get(Objective, objective_id)
    if o is None:
        raise NotFound("Objective not found")
    o.status = "dropped"


@router.get("/reviews")
async def reviews(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(Review).order_by(Review.created_at.desc()).limit(26))).scalars()
    notes = [strategy.review_view(r) for r in rows]
    return {"items": [{**n, "numbers": _numbers(n["numbers"] or {}, ctx.role)} for n in notes]}


class AskIn(BaseModel):
    text: str = Field(min_length=3, max_length=2000)


@router.get("/simulate/baseline")
async def baseline(ctx: BusinessDep) -> dict[str, Any]:
    """What the simulation believes about the business today, and where each number came from."""
    from projectx.spine.tenancy.service import role_at_least

    b = await sim.calibrate(ctx.session, ctx.business)
    shown = [a for a in b.assumptions if role_at_least(ctx.role, "admin") or a.name != sim.PAYROLL]  # pay is for admins
    return {"currency": b.currency, "assumptions": [a.__dict__ for a in shown]}


@router.get("/drivers")
async def drivers(ctx: BusinessDep) -> dict[str, Any]:
    """Every driver of the business measured from its own records: a distribution, a quality score, and what's
    missing. Read-only: nothing is stored or changed."""
    from projectx.modules.strategy.engine.drivers import extract
    from projectx.modules.strategy.engine.read import read_history

    history = await read_history(ctx.session, ctx.business)
    from projectx.spine.policy.models import PolicySettings

    end_of_today = today_in(ctx.business.timezone) + timedelta(days=1)  # today's records count
    policy = await ctx.session.get(PolicySettings, ctx.business_id)
    changed = bool(policy and policy.degraded_modules)
    # When the change detector says conditions shifted, older weeks say less about today: remember half as long.
    view = extract(history, end_of_today, half_life_weeks=4.0 if changed else 8.0).view()
    view["conditions_changed"] = sorted(policy.degraded_modules) if changed and policy else []
    return view


@router.post("/simulate")
async def simulate(body: sim.Question, ctx: BusinessDep) -> dict[str, Any]:
    """Run exact settings: the scenario next to doing nothing, with goal probabilities."""
    return await asking.run(ctx.services, ctx.business_id, ctx.user.id, body)


@router.post("/simulate/ask")
async def simulate_ask(body: AskIn, ctx: BusinessDep) -> dict[str, Any]:
    """Ask in plain words: "what if I hire two salespeople?", "will we hit 10 lakh revenue by March?"."""
    return await asking.ask(ctx.services, ctx.business_id, ctx.user.id, body.text)


@router.get("/simulations")
async def simulations(ctx: BusinessDep) -> dict[str, Any]:
    rows = (
        await ctx.session.execute(select(SimulationRun).order_by(SimulationRun.created_at.desc()).limit(50))
    ).scalars()
    return {
        "items": [
            {
                "id": str(r.id),
                "asked": r.asked,
                "summary": r.summary,
                "question": r.question,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.get("/simulations/{run_id}")
async def simulation(run_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    r = await ctx.session.get(SimulationRun, run_id)
    if r is None:
        raise NotFound("Simulation not found")
    return {"id": str(r.id), "asked": r.asked, "summary": r.summary, "question": r.question, **r.result}


# ---------------------------------------------------------------- demand check and the entry rule


class DemandIn(BaseModel):
    idea: str = Field(min_length=3, max_length=300)
    promise: str = Field(min_length=3, max_length=300)
    landing_page_id: uuid.UUID | None = None
    target_signups: int = Field(default=100, ge=1, le=100_000)
    target_conversations: int = Field(default=3, ge=0, le=100)
    days: int = 30


@router.post("/demand-checks", status_code=201)
async def start_demand_check(body: DemandIn, ctx: OwnerDep) -> dict[str, Any]:
    from projectx.modules.strategy import demand

    c = await demand.start(
        ctx.session,
        ctx.business,
        idea=body.idea,
        promise=body.promise,
        page_id=body.landing_page_id,
        target_signups=body.target_signups,
        target_conversations=body.target_conversations,
        days=body.days,
        user_id=ctx.user.id,
    )
    return demand.view(c)


@router.get("/demand-checks")
async def demand_checks(ctx: BusinessDep) -> dict[str, Any]:
    from projectx.modules.strategy import demand
    from projectx.modules.strategy.models import DemandCheck

    rows = (await ctx.session.execute(select(DemandCheck).order_by(DemandCheck.created_at.desc()))).scalars()
    today = today_in(ctx.business.timezone)
    return {"items": [{**demand.view(c), "progress": await demand.progress(ctx.session, c, today)} for c in rows]}


@router.get("/demand-checks/{check_id}")
async def demand_check(check_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    from projectx.modules.strategy import demand

    c = await demand.get(ctx.session, check_id)
    progress = await demand.evaluate(ctx.session, ctx.business, c)  # may pass or fail it: before the view
    return {**demand.view(c), "progress": progress}


class DemandPatch(BaseModel):
    landing_page_id: uuid.UUID | None = None
    stop: bool = False


@router.patch("/demand-checks/{check_id}")
async def change_demand_check(check_id: uuid.UUID, body: DemandPatch, ctx: OwnerDep) -> dict[str, Any]:
    """Link the page that counts sign-ups (without one a check can never pass), or stop a check."""
    from projectx.modules.strategy import demand

    c = await demand.get(ctx.session, check_id)
    await demand.change(ctx.session, c, page_id=body.landing_page_id, stop=body.stop)
    progress = await demand.evaluate(ctx.session, ctx.business, c)  # a page that already has the sign-ups passes it
    return {**demand.view(c), "progress": progress}


class ConversationIn(BaseModel):
    who: str = Field(min_length=1, max_length=200)
    outcome: str
    note: str = Field(default="", max_length=2000)


@router.post("/demand-checks/{check_id}/conversations")
async def log_conversation(check_id: uuid.UUID, body: ConversationIn, ctx: EditorDep) -> dict[str, Any]:
    from projectx.modules.strategy import demand

    c = await demand.get(ctx.session, check_id)
    await demand.log_conversation(ctx.session, c, who=body.who, outcome=body.outcome, note=body.note)
    progress = await demand.evaluate(ctx.session, ctx.business, c)  # may pass or fail it: before the view
    return {**demand.view(c), "progress": progress}


@router.get("/entry")
async def entry_rule(ctx: BusinessDep) -> dict[str, Any]:
    """Is this business admitted: already earning, or passed a demand check?"""
    from projectx.modules.strategy import demand

    return await demand.entry(ctx.session, ctx.business)


class RiskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    module: str = Field(default="", max_length=30)
    likelihood: int = Field(default=3, ge=1, le=5)
    impact: int = Field(default=3, ge=1, le=5)
    mitigation: str = Field(default="", max_length=1000)
    owner_user_id: uuid.UUID | None = None


class RiskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    module: str | None = Field(default=None, max_length=30)
    likelihood: int | None = Field(default=None, ge=1, le=5)
    impact: int | None = Field(default=None, ge=1, le=5)
    mitigation: str | None = Field(default=None, max_length=1000)
    owner_user_id: uuid.UUID | None = None
    status: str | None = None
    review_days: int | None = Field(default=None, ge=1, le=365)
    reason: str | None = Field(default=None, max_length=200)


@router.get("/risks")
async def risk_register(ctx: BusinessDep, include_closed: bool = False) -> dict[str, Any]:
    from projectx.modules.strategy import risks

    rows = await risks.register(ctx.session, include_closed=include_closed)
    return {"items": [risks.view(r) for r in rows], "summary": risks.summary(rows)}


@router.post("/risks", status_code=201)
async def add_risk(body: RiskIn, ctx: EditorDep) -> dict[str, Any]:
    from projectx.modules.strategy import risks

    r = await risks.add(
        ctx.session, ctx.business_id, today=today_in(ctx.business.timezone), user_id=ctx.user.id, **body.model_dump()
    )
    return risks.view(r)


@router.post("/risks/look")
async def look_for_risks(ctx: EditorDep) -> dict[str, Any]:
    """Run the Monday look now: what the rules find goes on the list, what is no longer true is closed."""
    from projectx.modules.strategy import risks

    found = strategy.find_risks(await strategy.company_numbers(ctx.session, ctx.business_id))
    counts = await risks.sync(ctx.session, ctx.business_id, found, today_in(ctx.business.timezone))
    return {"found": len(found), **counts}


@router.patch("/risks/{risk_id}")
async def change_risk(risk_id: uuid.UUID, body: RiskPatch, ctx: EditorDep) -> dict[str, Any]:
    from projectx.modules.strategy import risks

    r = await risks.get(ctx.session, risk_id)
    await risks.update(
        ctx.session,
        ctx.business_id,
        r,
        user_id=ctx.user.id,
        today=today_in(ctx.business.timezone),
        changes=body.model_dump(exclude_unset=True),
    )
    return risks.view(r)
