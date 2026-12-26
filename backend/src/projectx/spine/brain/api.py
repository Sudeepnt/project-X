"""The brain: is the world still the one we planned for, did our forecasts come true, and how is each department
scoring?"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter
from sqlalchemy import select

from projectx.api.deps import BusinessDep, OwnerDep
from projectx.kernel.errors import NotFound
from projectx.kernel.time import today_in, utcnow
from projectx.spine.brain import coach, detector, forecasts
from projectx.spine.brain.models import Forecast, Signal
from projectx.spine.brain.scorecard import scorecard
from projectx.spine.brain.words import department
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job, periodic
from projectx.spine.policy.models import PolicySettings
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from projectx.services import Services

router = APIRouter(prefix="/api/v1/b/{business_id}/brain", tags=["brain"])


@periodic("spine.brain.schedule_checks", every=timedelta(hours=6))
async def schedule_checks(services: Services, now: datetime) -> None:
    """Once a day per business, in its own morning: code only, no model, so it's cheap to run for everyone."""
    async with services.db.session() as session:
        rows = (await session.execute(select(Business.id, Business.timezone).where(Business.status == "active"))).all()
        for business_id, tz in rows:
            local = today_in(tz)
            day = local.isoformat()
            await enqueue(
                session, "spine.brain.detect", business_id=business_id, idempotency_key=f"detect:{business_id}:{day}"
            )
            if local.weekday() == 0:  # the coach writes on Mondays
                week = f"{local.isocalendar().year}-W{local.isocalendar().week:02d}"
                await enqueue(
                    session, "spine.brain.coach", business_id=business_id, idempotency_key=f"coach:{business_id}:{week}"
                )


@job("spine.brain.detect", max_attempts=3, timeout_s=300, priority=55)
async def detect_job(ctx: JobContext) -> dict[str, Any] | None:
    result = await detector.check(ctx.services, ctx.require_business())
    return {"new_shifts": result.get("new_shifts", {})}


@router.get("/conditions")
async def conditions(ctx: BusinessDep) -> dict[str, Any]:
    """The change detector's latest reading of every signal, and which departments are being careful."""
    policy = await ctx.session.get(PolicySettings, ctx.business_id)
    rows = (await ctx.session.execute(select(Signal).order_by(Signal.module, Signal.key))).scalars()
    return {
        "careful_in": dict(policy.degraded_modules) if policy else {},
        "signals": [
            {
                "key": s.key,
                "module": s.module,
                "label": detector.LABELS.get(s.key, s.key.replace("_", " ").capitalize()),
                "status": s.status,
                "recent": s.recent,
                "usual": s.usual,
                "since": s.since.isoformat() if s.since else None,
                "detail": s.detail,
            }
            for s in rows
        ],
    }


@router.post("/conditions/check")
async def check_now(ctx: OwnerDep) -> dict[str, Any]:
    return await detector.check(ctx.services, ctx.business_id)


@router.post("/conditions/{module}/reviewed")
async def mark_reviewed(module: str, ctx: OwnerDep) -> dict[str, Any]:
    """You've looked at what changed: autonomy in this department can climb again."""
    if not await detector.reviewed(ctx.services, ctx.business_id, module, ctx.user.id):
        raise NotFound(f"{department(module)} isn't in careful mode")
    return {"module": module, "careful": False}


@router.get("/forecasts")
async def list_forecasts(ctx: BusinessDep, status: str | None = None) -> dict[str, Any]:
    stmt = select(Forecast).order_by(Forecast.created_at.desc()).limit(200)
    if status:
        stmt = stmt.where(Forecast.status == status)
    rows = list((await ctx.session.execute(stmt)).scalars())
    every = list((await ctx.session.execute(select(Forecast))).scalars())
    return {
        "currency": ctx.business.currency,
        "items": [forecasts.forecast_view(f) for f in rows],
        "track_record": forecasts.calibration(every),
    }


@router.post("/forecasts/check")
async def check_forecasts(ctx: OwnerDep) -> dict[str, Any]:
    return {"checked": await forecasts.check_due(ctx.services, ctx.business_id, utcnow())}


@router.get("/scorecard")
async def get_scorecard(ctx: BusinessDep, weeks: int = 4) -> dict[str, Any]:
    from projectx.spine.billing.plans import entitlements

    price = float(entitlements(ctx.business).price_usd_month)
    return await scorecard(ctx.session, ctx.business_id, price, utcnow(), weeks=max(1, min(weeks, 26)))


@job("spine.brain.coach", max_attempts=3, timeout_s=300, priority=70)
async def coach_job(ctx: JobContext) -> dict[str, Any] | None:
    from projectx.spine.billing.plans import entitlements

    business_id = ctx.require_business()
    async with ctx.services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return None
        out = await coach.send(session, business_id, float(entitlements(business).price_usd_month), utcnow())
    return {"lines": len(out["lines"])}


@router.get("/coach")
async def coach_note(ctx: BusinessDep) -> dict[str, Any]:
    """This week's note from the coach, as it would be sent on Monday."""
    from projectx.spine.billing.plans import entitlements

    return await coach.note(ctx.session, ctx.business_id, float(entitlements(ctx.business).price_usd_month), utcnow())


@router.get("/prediction")
async def prediction(ctx: BusinessDep) -> dict[str, Any]:
    """What happens next to a business like this one: next month's revenue as a range, from shared patterns."""
    from projectx.spine.brain.predict import predict

    return await predict(ctx.services, ctx.business_id, utcnow())
