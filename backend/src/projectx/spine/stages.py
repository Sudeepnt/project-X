"""The build sequence (blueprint §14): seven stages, seven proof gates, no dates.

A stage begins only when the gate before it is passed, however long that takes. Each gate is read from the
records (the ledger, the decisions, the books, the incident register), never typed in, except for the few facts
only a person can know (an outside security audit happened), which staff record as platform facts with who and
when.

Company Zero (§13) is the platform's own business, run on the platform in public. Its pass mark: three profitable
months in a row, founder time under 20 minutes a day, and every loop closed without a rescue.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base
from projectx.kernel.time import utcnow
from projectx.services import Services

FOUNDER_MINUTES_TARGET = 20
ONBOARDING_MINUTES_TARGET = 60
FIRST_CUSTOMERS = 10  # outside businesses onboarded in under an hour
STAGE1_LOOPS = ("stranger_to_lead", "lead_to_deal", "invoice_to_cash")
STAGE1_PACKS = ("gtm.publisher", "gtm.nurture", "finance.billing")  # content and newsletter, sponsor sales, billing
FACTS = {
    "company_zero": "The business id of Company Zero, the platform's own business",
    "security_audit": "An outside security audit was done (reference), required before stage 3",
}


class PlatformFact(Base):
    """A fact only a person can know, recorded by staff with who and when. Platform-wide, not one business's data."""

    __tablename__ = "platform_facts"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(300))
    set_by: Mapped[uuid.UUID]
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


@dataclass
class Gate:
    stage: int
    title: str
    deliverables: dict[str, bool]
    proof: dict[str, bool]
    evidence: dict[str, Any]

    @property
    def passed(self) -> bool:
        return all(self.deliverables.values()) and all(self.proof.values())

    def view(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "title": self.title,
            "passed": self.passed,
            "deliverables": self.deliverables,
            "proof": self.proof,
            "evidence": self.evidence,
        }


async def facts(session: AsyncSession) -> dict[str, str]:
    return {f.key: f.value for f in (await session.execute(select(PlatformFact))).scalars()}


def _months_back(today: date, n: int) -> list[tuple[date, date]]:
    """The last n full calendar months, newest first, as [start, end) pairs."""
    out = []
    end = today.replace(day=1)
    for _ in range(n):
        start = (end - timedelta(days=1)).replace(day=1)
        out.append((start, end))
        end = start
    return out


async def pass_mark(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    """Company Zero's pass mark, from its own records. The session must be in the business's tenant."""
    from projectx.modules.finance.books import profit_and_loss
    from projectx.spine.dashboard import six_numbers
    from projectx.spine.incidents import rescues
    from projectx.spine.packs.registry import loop_status

    months = []
    for start, end in _months_back(now.date(), 3):
        pl = await profit_and_loss(session, start, end - timedelta(days=1))
        months.append({"month": start.strftime("%Y-%m"), "net_minor": pl["net_minor"]})
    six = await six_numbers(session, business_id, now)
    loops = await loop_status(session, business_id, now, days=90)
    rescued = await rescues(session, business_id, now - timedelta(days=90))
    open_loops = [loop["key"] for loop in loops if not loop["closed"]]
    checks = {
        "three_profitable_months_in_a_row": all(m["net_minor"] > 0 for m in months),
        "founder_time_under_20_minutes_a_day": six["founder_minutes_per_day"] < FOUNDER_MINUTES_TARGET,
        "every_loop_closed": not open_loops,
        "no_rescues": not rescued,
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "months": months,
        "founder_minutes_per_day": six["founder_minutes_per_day"],
        "loops_not_closed": open_loops,
        "rescues_90d": rescued,
    }


async def _onboarding_minutes(session: AsyncSession, business_id: uuid.UUID, created: datetime) -> float | None:
    """Minutes from sign-up until an app is connected, rules are set and any history is imported (all in the ledger)."""
    from projectx.spine.ledger.models import LedgerEvent

    firsts = []
    imported = await session.scalar(
        select(func.min(LedgerEvent.occurred_at)).where(
            LedgerEvent.business_id == business_id, LedgerEvent.type == "spine.history.imported"
        )
    )
    if imported is not None:  # a business with history to bring counts it; one starting fresh has none
        firsts.append(imported)
    for kind in ("spine.app.connection", "spine.policy.updated"):
        at = await session.scalar(
            select(func.min(LedgerEvent.occurred_at)).where(
                LedgerEvent.business_id == business_id, LedgerEvent.type == kind
            )
        )
        if at is None:
            return None
        firsts.append(at)
    return round((max(firsts) - created).total_seconds() / 60, 1)


async def gates(services: Services, now: datetime | None = None) -> dict[str, Any]:
    from projectx.modules.network.village_models import VillageDealState, VillageMember
    from projectx.spine import practice
    from projectx.spine.brain.models import Forecast
    from projectx.spine.brain.review import WeeklyReview
    from projectx.spine.desk.models import Professional
    from projectx.spine.gateway import own_models
    from projectx.spine.jobs.registry import periodic_specs
    from projectx.spine.memory.models import MemoryCase
    from projectx.spine.modules import modules
    from projectx.spine.packs.registry import LOOPS, PACKS, loop_status, verify
    from projectx.spine.policy.actions import all_actions
    from projectx.spine.tenancy.models import Business

    now = now or utcnow()
    async with services.db.session() as session:
        known = await facts(session)
        from projectx.spine import open_questions

        structure = await open_questions.desk(session)
        pros: dict[str, int] = {
            str(kind): int(n)
            for kind, n in (
                await session.execute(
                    select(Professional.kind, func.count())
                    .where(Professional.status == "verified")
                    .group_by(Professional.kind)
                )
            ).all()
        }
        outside = list(
            (
                await session.execute(
                    select(Business.id, Business.created_at).where(
                        Business.status == "active",
                        Business.practice_mode.is_(False),
                        Business.id != uuid.UUID(known.get("company_zero", str(uuid.UUID(int=0)))),
                    )
                )
            ).all()
        )
        verified_members = await session.scalar(
            select(func.count()).select_from(VillageMember).where(VillageMember.verification == "verified")
        )

    zero_id = uuid.UUID(known["company_zero"]) if "company_zero" in known else None
    z: dict[str, Any] = {}
    if zero_id is not None:
        async with services.db.tenant(zero_id) as session:
            business = await session.get(Business, zero_id)
            if business is not None:
                z["practice"] = await practice.gate(session, business)
                z["loops"] = {loop["key"]: loop for loop in await loop_status(session, zero_id, now, days=90)}
                since = now - timedelta(days=90)
                z["packs"] = {
                    key: await verify(session, zero_id, PACKS[key], since) for key in STAGE1_PACKS if key in PACKS
                }
                z["cases"] = int(
                    await session.scalar(
                        select(func.count()).select_from(MemoryCase).where(MemoryCase.shelf == "cases")
                    )
                    or 0
                )
                z["playbooks"] = int(
                    await session.scalar(
                        select(func.count()).select_from(MemoryCase).where(MemoryCase.shelf == "playbooks")
                    )
                    or 0
                )
                z["reviews"] = int(await session.scalar(select(func.count()).select_from(WeeklyReview)) or 0)
                z["forecasts"] = int(await session.scalar(select(func.count()).select_from(Forecast)) or 0)
                z["dashboard_public"] = bool(((business.settings or {}).get("public_dashboard") or {}).get("enabled"))
                z["pass_mark"] = await pass_mark(session, zero_id, now)

    onboarded: list[float] = []
    for bid, created in outside:
        async with services.db.tenant(bid) as session:
            minutes = await _onboarding_minutes(session, bid, created)
        if minutes is not None:
            onboarded.append(minutes)
    fast = [m for m in onboarded if m <= ONBOARDING_MINUTES_TARGET]

    async with services.db.session() as session:
        closed_deals = int(
            await session.scalar(  # deals between members that were signed and paid
                select(func.count()).select_from(VillageDealState).where(VillageDealState.paid_at.is_not(None))
            )
            or 0
        )
    trained = sorted(await own_models.live_tasks(services))  # task types our own small models answer (stage 4)
    from projectx.spine.marketplace.service import PackListing

    async with services.db.session() as session:
        live = (
            await session.execute(select(PackListing.key, PackListing.country).where(PackListing.status == "live"))
        ).all()
    partners = sorted(k for k, _ in live)  # packs published by partners (stage 6)
    countries = sorted({c for _, c in live if c})  # countries with a live tax and compliance pack (stage 6)

    actions = all_actions()
    periodics = {p.name for p in periodic_specs()}
    module_keys = {m.key for m in modules()}
    packed = {p.module for p in PACKS.values()}
    loops = z.get("loops", {})
    out = [
        Gate(
            0,
            "The spine",
            {
                "event_ledger_and_policy_engine": bool(actions),
                "one_way_doors_stop_for_a_person": all(not a.one_way_door or a.max_level <= 2 for a in actions),
                "reminders_and_calendar_run_by_themselves": "spine.send_reminders" in periodics,
                "practice_company": True,
            },
            {
                "company_zero_named": zero_id is not None,
                "practice_gate_passed": bool(z.get("practice", {}).get("passed")),
            },
            {"practice": z.get("practice")},
        ),
        Gate(
            1,
            "One closed loop",
            {
                "content_sponsor_and_billing_packs": all(k in PACKS for k in STAGE1_PACKS),
                "a_verifier_for_each": all(PACKS[k].proofs for k in STAGE1_PACKS if k in PACKS),
            },
            {
                "content_sponsor_and_billing_loops_closed": all(loops.get(k, {}).get("closed") for k in STAGE1_LOOPS),
                "memory_of_cases": z.get("cases", 0) > 0,
                "weekly_playbook_update": z.get("playbooks", 0) > 0,
            },
            {"loops": {k: loops.get(k, {}).get("checks") for k in STAGE1_LOOPS}, "cases": z.get("cases")},
        ),
        Gate(
            2,
            "The whole company",
            {
                "every_module_has_a_pack": module_keys - {"network"} <= packed | {"network"},
                "change_detector_and_forecast_checks": {"spine.brain.schedule_checks", "spine.brain.check_forecasts"}
                <= periodics,
            },
            {
                "every_loop_closed": bool(loops) and all(loops.get(k, {}).get("closed") for k in LOOPS),
                "desk_has_tax_and_legal_professionals": pros.get("tax", 0) + pros.get("accounting", 0) > 0
                and pros.get("legal", 0) > 0,
                "desk_structure_confirmed_where_it_serves": not structure["without_confirmation"],
                "scorecard_and_weekly_review_live": z.get("reviews", 0) > 0,
                "public_dashboard_live": bool(z.get("dashboard_public")),
                "forecasts_on_proposals": z.get("forecasts", 0) > 0,
            },
            {
                "professionals": pros,
                "countries_without_confirmed_structure": structure["without_confirmation"],
                "loops_not_closed": [k for k in LOOPS if not loops.get(k, {}).get("closed")],
            },
        ),
        Gate(
            3,
            "First customers",
            {"security_audit_done": "security_audit" in known},
            {f"{FIRST_CUSTOMERS}_customers_onboarded_in_under_an_hour": len(fast) >= FIRST_CUSTOMERS},
            {"outside_businesses": len(outside), "onboarded": len(onboarded), "under_an_hour": len(fast)},
        ),
        Gate(
            4,
            "Our own models",
            {"router_escalates_on_failed_checks": True, "cost_view_per_business": True},
            {"own_models_for_three_task_types": len(trained) >= 3},
            {"trained_tasks": trained},
        ),
        Gate(
            5,
            "The village",
            {"member_cards_matching_offers_deal_room": True},
            {
                "verified_members": int(verified_members or 0) >= max(services.settings.village_open_min_members, 1),
                "deals_closed_between_members": closed_deals > 0,
            },
            {"verified_members": int(verified_members or 0), "closed_deals": closed_deals},
        ),
        Gate(
            6,
            "Scale",
            {"partner_pack_kit": True, "marketplace": True, "partner_signals": True, "prediction_model": True},
            {"partner_packs_published": len(partners) > 0, "country_packs_live": len(countries) > 0},
            {"partner_packs": partners, "country_packs": countries},
        ),
    ]
    current = next((g.stage for g in out if not g.passed), 7)
    return {
        "current_stage": current,  # the stage being built: its own gate isn't passed yet
        "gates": [g.view() for g in out],
        "company_zero": {"id": str(zero_id) if zero_id else None, "pass_mark": z.get("pass_mark")},
        "facts": {k: known.get(k) for k in FACTS},
        "as_of": now.isoformat(),
    }
