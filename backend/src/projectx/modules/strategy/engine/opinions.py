"""The simulation gives opinions by itself.

Every few hours a schedule queues one small job per active business, and never does a business's work itself. A job:
1. sets the opinions whose period has passed beside what really happened (held up, or not);
2. takes a fingerprint of the business's numbers and stops there if nothing changed since the last look;
3. otherwise runs the engine's standing questions and keeps at most three plain opinions.

An opinion is written by code from the engine's numbers; no model is called anywhere in this file, so an automatic
look costs no AI money whether or not anything changed. Each opinion says what it says, why, how far to trust it,
what it is based on, one thing to do (a link, never an action taken), the guesses it rests on, and what set it off.
A new opinion replaces the old one in its slot; the old one is kept as history and still checked on its date.
An opinion is an estimate with its chance, never advice from a professional, and it never acts: the most its link
does is open the screen where a person decides, and what that screen proposes still goes through the decision cards.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import today_in, utcnow
from projectx.modules.strategy import outside
from projectx.modules.strategy import sells as selling
from projectx.modules.strategy.engine import campaigns as camp
from projectx.modules.strategy.engine import card as cards
from projectx.modules.strategy.engine import run as engine_run
from projectx.modules.strategy.engine.drivers import Driver
from projectx.modules.strategy.engine.history import History
from projectx.modules.strategy.engine.montecarlo import FUNNEL, LEVERS, Goal, Spec, simulate
from projectx.modules.strategy.engine.whatifs import to_record
from projectx.modules.strategy.models import Opinion, OpinionRun
from projectx.spine.bus import BusContext, on
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job, periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from projectx.services import Services

log = structlog.get_logger("opinions")

ENGINE_VERSION = "v2.3"  # change it when the engine's maths changes: every business then gets a fresh look
MAX_AGE_DAYS = 7  # with nothing changed, look again anyway after this long: a deadline has come closer
MAX_SHOWN = 3
OUTLOOK_MONTHS = 3
OUTLOOK_DAYS = 91
SAME_ODDS = 0.05  # a chance that moved less than this is the same opinion, not a new one
SAME_WITHIN = 0.03  # a campaign "doesn't hurt the goal" when the chance stays inside this
CASH_WARNING = 0.8  # under this chance of the cash lasting, the opinion is a warning
AGENT = Actor.agent("strategy.simulation")
LABEL = "Estimates worked out from your own records, each with its chance. Not professional advice."


class OpinionsRefreshed(EventData):
    run_id: str
    trigger: str  # daily | goal | campaign | sales | money | people | ... | asked: what set the look off
    opinions: int
    changed: int


class OpinionChecked(EventData):
    opinion_id: str
    slot: str
    outcome: str  # held | missed | cannot_tell


register_event(
    "strategy.opinions.refreshed",
    "The simulation looked at the numbers by itself and wrote opinions",
    OpinionsRefreshed,
)
register_event("strategy.opinion.checked", "An opinion was set beside what really happened", OpinionChecked)


# ---------------------------------------------------------------- has anything changed?


def _goal_mark(goal: Any) -> list[Any]:
    return [
        str(goal.id),
        goal.metric,
        goal.unit,
        float(goal.target_value),
        float(goal.current_value or 0),
        goal.deadline.isoformat(),
    ]


def fingerprint(history: History, goal: Any | None, flagged: list[str], news: list[Any] | None = None) -> str:
    """The business's numbers as one short code. It moves when a record the engine reads is added or changed, and
    not because a day went by. Counts and sums only."""
    h = history
    material = {
        "v": ENGINE_VERSION,
        "leads": [len(h.leads), sum(len(x.reached) for x in h.leads), sum(1 for x in h.leads if x.campaign)],
        "deals": [
            len(h.deals),
            sum(d.value_minor for d in h.deals),
            sum(1 for d in h.deals if d.won is True),
            sum(1 for d in h.deals if d.won is False),
        ],
        "invoices": [len(h.invoices), sum(i.total_minor for i in h.invoices), sum(1 for i in h.invoices if i.paid_on)],
        "retainers": [
            len(h.retainers),
            sum(r.monthly_minor for r in h.retainers),
            sum(1 for r in h.retainers if r.ended),
        ],
        "ads": [sum(a.spend_minor for a in h.ads), sum(a.leads for a in h.ads)],
        "campaigns": sorted((c.key, c.status) for c in h.campaigns.values()),
        "campaign_ads": [sum(a.spend_minor for a in h.campaign_ads), sum(a.leads for a in h.campaign_ads)],
        "cash": sum(v for _, v in h.cash),
        "income": sum(v for _, v in h.income),
        "expenses": sum(v for _, v in h.expenses),
        "open": [sum(1 for d in h.deals if d.won is None), sum(d.value_minor for d in h.deals if d.won is None)],
        "expected": sorted(d.expected.isoformat() for d in h.deals if d.won is None and d.expected),
        "owing": sum(v for _, v in h.owing),
        "bills": [len(h.bills), sum(b.amount_minor for b in h.bills), sum(1 for b in h.bills if b.paid_on)],
        "sold": [len(h.sold), sum(x.amount_minor for x in h.sold), sum(1 for x in h.sold if x.billed)],
        "people": [len(h.people), sum(x.monthly_minor for x in h.people), sum(1 for x in h.people if x.end)],
        "payroll": len(h.payroll),
        "contracts": sorted([c.ends.isoformat(), c.value_minor, c.renews] for c in h.contracts),
        "prices": h.prices_per_year,
        "news": news or [],
        "goal": None if goal is None else _goal_mark(goal),
        "flagged": sorted(flagged),
    }  # fmt: skip
    return hashlib.sha256(json.dumps(material, sort_keys=True, default=str).encode()).hexdigest()


# ---------------------------------------------------------------- the words


def tenths(p: float) -> int:
    return max(1, min(9, round(p * 10)))


def chance(p: float) -> str:
    """A chance in coarse words: the engine's own margin is a few points, and a founder decides on tenths."""
    if p < 0.05:
        return "less than a 1 in 10 chance"
    if p > 0.95:
        return "more than a 9 in 10 chance"
    n = tenths(p)
    return f"about {'an' if n == 8 else 'a'} {n} in 10 chance"


def _basis(d: Driver) -> str:
    if "minor" in d.unit:  # a note about money carries a raw amount; say how much it rests on instead
        n = d.quality.observations
        return f"{d.label}: from {n} record{'s' * (n != 1)}."
    return f"{d.label}: {d.note}"


@dataclass
class Draft:
    slot: str
    rank: int
    say: str
    reason: str = ""
    level: str = "info"
    trust: str = "none"
    trust_reason: str = ""
    based_on: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    rests_on: list[str] = field(default_factory=list)
    claim: dict[str, Any] | None = None
    action: dict[str, Any] = field(default_factory=dict)
    check_on: date | None = None

    def detail(self) -> dict[str, Any]:
        return {
            "v": 1,
            "trust_reason": self.trust_reason,
            "based_on": self.based_on[:4],
            "missing": self.missing[:4],
            "rests_on": self.rests_on[:6],
            "claim": self.claim,
        }


def _trust(part: dict[str, Any]) -> tuple[str, str]:
    conf = part.get("confidence") or {}
    reasons = conf.get("reasons") or []
    return str(conf.get("level") or "none"), str(reasons[0]) if reasons else ""


def _missing(part: dict[str, Any]) -> list[str]:
    """What would make it surer: what can't be worked out yet and why, then what to record that isn't said already."""
    unavailable = list((part.get("result") or {}).get("unavailable", {}).values())
    said = " ".join(unavailable).lower()
    more = [
        tip
        for tip in ((part.get("confidence") or {}).get("firm_up") or [])
        if tip.lower().removeprefix("record ").rstrip(".") not in said
    ]
    return list(dict.fromkeys([*unavailable, *more]))


CARRY_ON = "Nothing else changes: the business carries on as it has in recent weeks."


def build(
    loaded: engine_run.Loaded,
    goal_row: Any | None,
    goal: Goal | None,
    today: date,
    sources: dict[str, camp.Source],
    news: Draft | None = None,
) -> list[Draft]:
    """The opinions worth a glance today, most important first. Plain code over the engine's answers."""
    ds, start = loaded.ds, loaded.start
    cur = ds.currency
    d = engine_run.compute_defaults(loaded, goal, goal_row is not None, today)
    odds, forecast, move = d["goal_odds"], d["forecast"], d["cheapest_change"]
    out: list[Draft] = [news] if news is not None else []
    horizon = goal_row.deadline if goal_row is not None else today + timedelta(days=OUTLOOK_DAYS)

    # 1. the goal, as things are
    p0: float | None = None
    if goal is not None and goal_row is not None and odds.get("status") == "ok" and odds["result"]["status"] == "ok":
        scored = odds["result"]["goals"][0]
        if scored["probability"] is not None:
            p0 = float(scored["probability"])
            trust, why = _trust(odds)
            keys = ["leads_per_week", FUNNEL[goal.kind][0]] if goal.kind in FUNNEL else list(LEVERS)[:5]
            out.append(
                Draft(
                    slot="goal",
                    rank=10,
                    level="good" if p0 >= 0.7 else "warning" if p0 < 0.4 else "info",
                    say=f"As things are, there is {chance(p0)} of reaching your goal “{goal.label}” in time.",
                    reason=odds["card"]["headline"],
                    trust=trust,
                    trust_reason=why,
                    based_on=[_basis(ds.drivers[k]) for k in keys if k in ds.drivers and not ds.drivers[k].missing],
                    missing=_missing(odds),
                    rests_on=[*odds["result"]["assumptions"], CARRY_ON],
                    claim={
                        "kind": "goal",
                        "goal_id": str(goal_row.id),
                        "odds": round(p0, 4),
                        "deadline": goal_row.deadline.isoformat(),
                    },
                    action={
                        "label": "Open your goal",
                        "area": "goals",
                        "record": {"kind": "goal", "id": str(goal_row.id)},
                    },
                    check_on=goal_row.deadline,
                )
            )
        elif scored.get("reason"):
            out.append(_no_odds(str(scored["reason"])))
    elif goal_row is not None and odds.get("status") == "ok":
        out.append(_no_odds("; ".join(to_record(odds["result"].get("missing", []))) or "The records it needs."))
    elif goal_row is not None:
        out.append(_no_odds(str(odds.get("note") or "")))

    # 2. the smallest change that gets there
    if move.get("status") == "ok":
        trust, why = _trust(odds if p0 is not None else forecast)
        nudge, label = float(move["nudge"]), str(move["label"]).lower()
        verb, way = ("raise", "up") if nudge > 0 else ("lower", "down")
        if move.get("metric") == "odds":
            say = (
                f"The smallest single change that would get you there: {verb} {label} by {abs(nudge):.0%}. That takes "
                f"the chance of reaching your goal to {chance(float(move['result'])).removesuffix(' chance')}."
            )
        else:
            say = (
                f"The smallest single change that would lift revenue: {verb} {label} by {abs(nudge):.0%}. That lifts "
                f"typical revenue over the next three months by about {float(move['result']):.0%}."
            )
        out.append(
            Draft(
                slot="move",
                rank=20,
                say=say,
                reason="Each measured number was nudged in turn, smallest nudge first, with everything else left as "
                "it is. What the change costs you in effort is yours to judge.",
                trust=trust,
                trust_reason=why,
                based_on=[_basis(ds.drivers[move["driver"]])],
                rests_on=[
                    f"{move['label']} can be moved by {abs(nudge):.0%} without anything else changing.",
                    CARRY_ON,
                ],
                claim={"kind": "suggestion"},
                action={
                    "label": "Try it as a what-if",
                    "area": "what-if",
                    "ask": f"{move['label']} {way} {abs(nudge):.0%}",
                    "what": {"driver": {"driver": move["driver"], "change_pct": round(nudge * 100, 2)}},
                },
                check_on=horizon,
            )
        )

    # 3. one campaign worth a look: one that can stop without hurting the goal, else the one the goal leans on
    if goal is not None and p0 is not None:
        campaign = _campaign(loaded, goal, goal_row, sources, _trust(odds))
        if campaign is not None:
            out.append(campaign)

    # 4. the next three months, and whether the cash lasts
    if forecast["result"]["status"] == "ok":
        totals = forecast["result"]["totals"]
        metric = "revenue" if "revenue" in totals else "leads"
        trust, why = _trust(forecast)
        keys = list(LEVERS)[:5] if metric == "revenue" else ["leads_per_week"]
        out.append(
            Draft(
                slot="outlook",
                rank=40,
                say=forecast["card"]["headline"],
                reason=f"Worked out by playing your own recent numbers forward {forecast['result']['runs']:,} times.",
                trust=trust,
                trust_reason=why,
                based_on=[_basis(ds.drivers[k]) for k in keys if k in ds.drivers and not ds.drivers[k].missing][:4],
                missing=_missing(forecast),
                rests_on=[*forecast["result"]["assumptions"], CARRY_ON],
                claim={
                    "kind": "range",
                    "metric": metric,
                    "low": totals[metric]["p10"],
                    "high": totals[metric]["p90"],
                    "from": ds.as_of.isoformat(),
                    "to": (ds.as_of + timedelta(days=OUTLOOK_DAYS)).isoformat(),
                },
                action={"label": "Ask a what-if", "area": "what-if"},
                check_on=ds.as_of + timedelta(days=OUTLOOK_DAYS),
            )
        )
        lowest = forecast["result"].get("lowest_cash")
        if lowest is not None and start.cash_minor is not None:
            floor = Goal(kind="cash_floor", target=0, by_month=OUTLOOK_MONTHS, label="Never run out of cash")
            lasts = simulate(ds, start, Spec(months=OUTLOOK_MONTHS, goals=[floor])).goal_result(floor)["probability"]
            if lasts is not None:
                warning = lasts < CASH_WARNING
                out.append(
                    Draft(
                        slot="cash",
                        rank=0 if warning else 50,
                        level="warning" if warning else "good",
                        say=f"As things are, there is {chance(1 - lasts)} that the cash runs out within three months."
                        if warning
                        else f"As things are, there is {chance(lasts)} that the cash lasts the next three months.",
                        reason=f"Nine times in ten the lowest balance stays above {cards.money(lowest['p10'], cur)}; "
                        f"typically it is about {cards.money(lowest['p50'], cur)}.",
                        trust=trust,
                        trust_reason=why,
                        based_on=[_basis(ds.drivers[k]) for k in ("cash_on_hand", "monthly_costs") if k in ds.drivers],
                        rests_on=[*forecast["result"]["assumptions"], CARRY_ON],
                        claim={
                            "kind": "cash",
                            "odds_lasts": round(float(lasts), 4),
                            "start_cash": start.cash_minor,
                            "from": ds.as_of.isoformat(),
                            "to": (ds.as_of + timedelta(days=OUTLOOK_DAYS)).isoformat(),
                        },
                        action={
                            "label": "See what would help",
                            "area": "what-if",
                            "ask": "Will we run out of cash in the next 6 months?",
                        },
                        check_on=ds.as_of + timedelta(days=OUTLOOK_DAYS),
                    )
                )

    # 5. nothing to go on yet: say so, and say what to record. Never a figure.
    if not [o for o in out if o.slot != "outside"]:
        needs = to_record(forecast["result"].get("missing", []))
        out.append(
            Draft(
                slot="data",
                rank=60,
                say="There isn't enough on record yet for the simulation to say where the business is heading.",
                reason="It gives no figure until it can work one out from your own records.",
                missing=needs,
                action={"label": "Add your contacts and deals", "area": "audience"},
            )
        )
    by_slot: dict[str, Draft] = {}
    for o in sorted(out, key=lambda o: o.rank):
        by_slot.setdefault(o.slot, o)
    return list(by_slot.values())[:MAX_SHOWN]


def from_outside(row: Any, e: dict[str, Any], today: date) -> Draft:
    """Something came out that does what this business sells: what it means and what to charge, as an opinion."""
    said = outside.meaning(row, e)
    share = e["share"] or 0.0
    big = share >= outside.BIG_SHARE or e["shows"] == "showing"
    who = "found by Project X, not checked by a person yet" if not row.checked else "checked by our team"
    took = f"{e['take']:.0%} of the customers for this work go to it, as your deals since then show."
    if not e["measured"]:
        took = "1 in 4 of the customers for this work go to it: assumed, nobody can know this yet."
    work_name = str(e["work_name"]).lower()
    based = [f"Where it was found: {row.source}{f', {row.published_on.isoformat()}' if row.published_on else ''}."]
    if e["share"] is not None:
        based.append(f"Your won deals in the last year: {e['won_deals']} name {work_name}.")
    since, half_year = e["after"]["closed"], e["before"]["closed"]
    based.append(f"Such deals closed since it came out: {since}; in the half year before: {half_year}.")
    return Draft(
        slot="outside",
        rank=5 if big else 25,
        level="warning" if big else "info",
        say=f"New outside: “{row.title[:140]}”. {said['means']}"[:600],
        reason=said["do"] or f"It was {who}.",
        trust="medium" if row.checked and e["measured"] else "low",
        trust_reason=f"It was {who}. How many customers will go to it "
        + ("is read from few deals." if e["measured"] else "is an assumption."),
        based_on=based,
        missing=[] if e["share"] is not None else ["Won deals with a title that says what was sold"],
        rests_on=[took, "A lower price keeps half of those who would go.", CARRY_ON],
        claim={
            "kind": "outside",
            "id": str(row.id),
            "work": row.work,
            "share": round(share, 2),
            "from": e["since"],
            "to": (today + timedelta(days=OUTLOOK_DAYS)).isoformat(),
        },
        action={"label": "See what to charge", "area": "what-if", "record": {"kind": "outside", "id": str(row.id)}},
        check_on=today + timedelta(days=OUTLOOK_DAYS),
    )


def _no_odds(reason: str) -> Draft:
    return Draft(
        slot="data",
        rank=55,
        say="The simulation can't put a chance on your goal yet.",
        reason=reason,
        missing=[reason] if reason else [],
        action={"label": "Open your goal", "area": "goals"},
    )


def _campaign(
    loaded: engine_run.Loaded, goal: Goal, goal_row: Any, sources: dict[str, camp.Source], trust: tuple[str, str]
) -> Draft | None:
    ds, start, cur = loaded.ds, loaded.start, loaded.ds.currency
    running = [s for s in sources.values() if s.kind == "campaign" and s.contacts and s.status == "active"]
    paid = sorted((s for s in running if s.spend_per_month_minor > 0), key=lambda s: -s.spend_per_month_minor)[:3]
    leaned = max(running, key=lambda s: s.share, default=None)
    tried: dict[str, tuple[float, float, list[str]]] = {}
    fewer: dict[str, dict[str, float]] = {}
    m = goal.by_month

    def without(src: camp.Source) -> tuple[float, float, list[str]] | None:
        if src.key not in tried:
            spec, _ = camp.apply_changes(
                Spec(months=goal.by_month, goals=[goal]), [camp.CampaignChange(source=src.key, scale=0)], sources, ds
            )
            compared = engine_run.compare(ds, start, spec, loaded.history) if spec is not None else None
            if spec is None or compared is None or not compared["goals"]:
                return None
            g = compared["goals"][0]
            tried[src.key] = (float(g["before"]), float(g["after"]), list(spec.assumptions))
            fewer[src.key] = compared["typical"].get("leads", {})
        return tried[src.key]

    def draft(src: camp.Source, says: str, say: str, rests: list[str]) -> Draft:
        reason = f"It brought {src.contacts:,} of your new contacts in the last year, recent weeks counting more."
        typical = fewer.get(src.key) or {}
        if typical:
            reason += (
                f" Without it, new contacts over the next {m} month{'s' * (m != 1)} would typically come to about "
                f"{typical['after']:,.0f} instead of {typical['before']:,.0f}."
            )
        return Draft(
            slot="campaign",
            rank=30,
            say=say,
            reason=reason,
            trust=trust[0],
            trust_reason=trust[1],
            based_on=[_basis(ds.drivers["leads_per_week"])] if "leads_per_week" in ds.drivers else [],
            rests_on=rests,
            claim={"kind": "campaign", "campaign": src.key, "says": says, "goal_id": str(goal_row.id)},
            action={
                "label": "See it as a what-if",
                "area": "what-if",
                "ask": f"Stop {src.name}",
                "what": {"campaign": {"changes": [{"source": src.key, "scale": 0}]}},
            },
            check_on=goal_row.deadline,
        )

    for src in paid:
        found = without(src)
        if found is not None and (found[1] >= found[0] - SAME_WITHIN or chance(found[1]) == chance(found[0])):
            return draft(
                src,
                "free",
                f"Stopping “{src.name}” would free about {cards.money(src.spend_per_month_minor, cur)} a month, and "
                f"the chance of reaching your goal stays about the same ({chance(found[1])}).",
                found[2],
            )
    if leaned is not None and leaned.share >= 0.25:
        found = without(leaned)
        if found is not None and found[1] < found[0] - SAME_WITHIN and chance(found[1]) != chance(found[0]):
            return draft(
                leaned,
                "needed",
                f"“{leaned.name}” brings about {tenths(leaned.share)} in 10 of your new contacts. Without it, the "
                f"chance of reaching your goal falls from {chance(found[0]).removesuffix(' chance')} to "
                f"{chance(found[1]).removesuffix(' chance')}.",
                found[2],
            )
    return None


# ---------------------------------------------------------------- did it hold up?


def judge(claim: dict[str, Any] | None, history: History, goals: dict[str, Any], today: date) -> tuple[str, str]:
    """An opinion whose period has passed, set beside what happened: (held | missed | cannot_tell, why)."""
    kind = (claim or {}).get("kind")
    if kind == "goal" and claim:
        g = goals.get(str(claim.get("goal_id")))
        if g is None:
            return "cannot_tell", "The goal is no longer on record."
        if g.status == "stopped":
            return "cannot_tell", "The goal was stopped before its date."
        reached = g.status == "achieved" or float(g.current_value or 0) >= float(g.target_value)
        said = chance(float(claim["odds"]))
        happened = "the goal was reached" if reached else "the goal was not reached in time"
        return ("held" if reached == (float(claim["odds"]) >= 0.5) else "missed"), f"It said {said}; {happened}."
    if kind == "range" and claim:
        since, until = date.fromisoformat(claim["from"]), date.fromisoformat(claim["to"])
        if claim["metric"] == "revenue":
            actual = float(sum(v for d, v in history.income if since <= d < until))
            low, high, got = (cards.money(x, history.currency) for x in (claim["low"], claim["high"], actual))
        else:
            actual = float(sum(1 for x in history.leads if since <= x.arrived < until))
            low, high, got = (f"{x:,.0f}" for x in (claim["low"], claim["high"], actual))
        inside = float(claim["low"]) <= actual <= float(claim["high"])
        return ("held" if inside else "missed"), f"It said between {low} and {high}; it came to {got}."
    if kind == "cash" and claim:
        since, until = date.fromisoformat(claim["from"]), date.fromisoformat(claim["to"])
        balance = lowest = float(claim["start_cash"])
        for _, v in sorted((d, v) for d, v in history.cash if since <= d < until):
            balance += v
            lowest = min(lowest, balance)
        lasted = lowest >= 0
        said = chance(float(claim["odds_lasts"]))
        happened = "the cash lasted" if lasted else "the cash ran out"
        return ("held" if lasted == (float(claim["odds_lasts"]) >= 0.5) else "missed"), (
            f"It said {said} that the cash would last; {happened}."
        )
    if kind == "campaign" and claim:
        rec = history.campaigns.get(str(claim.get("campaign", "")).split(":", 1)[-1])
        g = goals.get(str(claim.get("goal_id")))
        if rec is None or g is None or rec.status == "active":
            return "cannot_tell", "It wasn't tried: the campaign kept running, so there is nothing to set it beside."
        reached = g.status == "achieved" or float(g.current_value or 0) >= float(g.target_value)
        happened = "the goal was reached" if reached else "the goal was not reached"
        held = reached if claim.get("says") == "free" else not reached
        return ("held" if held else "missed"), f"The campaign was stopped and {happened}."
    if kind == "suggestion":
        return "cannot_tell", "A suggestion: whether it was tried isn't on record, so it can't be checked."
    return "cannot_tell", "There is nothing on record to set it beside."


async def check_due(session: AsyncSession, business: Business, history: History, today: date) -> int:
    """Mark every opinion whose date has come as held up or not. Replaced ones are checked too: they were said."""
    from projectx.modules.gtm.models.strategy import Goal as GtmGoal

    waiting = select(Opinion).where(Opinion.outcome == "open", Opinion.check_on <= today)
    due = (await session.scalars(waiting.order_by(Opinion.check_on).limit(200))).all()
    if not due:
        return 0
    ids = {str((o.detail.get("claim") or {}).get("goal_id")) for o in due} - {"None"}
    goals = {
        str(g.id): g
        for g in (await session.scalars(select(GtmGoal).where(GtmGoal.id.in_([uuid.UUID(i) for i in ids])))).all()
    }
    now = utcnow()
    for o in due:
        claim = o.detail.get("claim") or {}
        if claim.get("kind") == "outside":
            o.outcome, o.outcome_note = await outside.judge(session, business, claim)
        else:
            o.outcome, o.outcome_note = judge(claim, history, goals, today)
        o.checked_at = now
        await append(
            session,
            business_id=business.id,
            type="strategy.opinion.checked",
            actor=AGENT,
            subject=("opinion", o.id),
            data={"opinion_id": str(o.id), "slot": o.slot, "outcome": o.outcome},
        )
    return len(due)


# ---------------------------------------------------------------- one look at one business


def _same(old: Opinion, new: Draft) -> bool:
    """Is the new opinion the old one again? A chance that moved a point or two is not news."""
    if old.action != new.action or old.trust != new.trust or old.level != new.level:
        return False
    if old.say == new.say:
        return True
    a, b = (old.detail.get("claim") or {}), (new.claim or {})
    if a.get("kind") == b.get("kind") == "outside":
        return a.get("id") == b.get("id") and abs(float(a["share"]) - float(b["share"])) < SAME_ODDS
    for key in ("odds", "odds_lasts"):
        if key in a and key in b and a.get("goal_id") == b.get("goal_id"):
            return abs(float(a[key]) - float(b[key])) < SAME_ODDS
    return False


async def refresh(services: Services, business_id: uuid.UUID, *, trigger: str = "daily") -> dict[str, Any]:
    """One automatic look. Returns what it did: `unchanged` (nothing was run) or `refreshed`.

    Two looks can run at the same moment, for two reasons. The one that finds, when it wants to write, that another
    wrote since it read may hold the older view, so it reads everything again."""
    for _ in range(3):
        out = await _refresh(services, business_id, trigger)
        if out["status"] != "overtaken":
            break
    return out


async def _refresh(services: Services, business_id: uuid.UUID, trigger: str) -> dict[str, Any]:
    from projectx.modules.gtm.models.strategy import Goal as GtmGoal

    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None or business.status != "active":
            return {"status": "skipped"}
        today = today_in(business.timezone)
        loaded = await engine_run.load(session, business)
        checked = await check_due(session, business, loaded.history, today)
        goal_row = (await session.scalars(select(GtmGoal).where(GtmGoal.status == "active"))).first()
        goal = engine_run.goal_from(goal_row, today) if goal_row is not None else None
        found = await outside.strongest(session, business, await selling.read(session, business))
        news = from_outside(*found, today) if found is not None else None
        seen = [str(found[0].id), found[0].checked, news.claim, news.reason] if found and news else []
        mark = fingerprint(loaded.history, goal_row, loaded.flagged, seen)
        last = await _last_run(session)
        if last is not None and last.fingerprint == mark and (today - last.as_of).days < MAX_AGE_DAYS:
            last.checked_at = utcnow()
            last.unchanged += 1
            return {"status": "unchanged", "checked": checked, "run_id": str(last.id)}
        read_after = last.id if last is not None else None
        if goal_row is not None:
            session.expunge(goal_row)
    sources = camp.measure(loaded.history, loaded.ds.as_of)
    drafts = await asyncio.to_thread(build, loaded, goal_row, goal, today, sources, news)

    async with services.db.tenant(business_id) as session:
        # one writer at a time for a business; a second look that arrives meanwhile finds the work done
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"opinions:{business_id}"}
        )
        last = await _last_run(session)
        if last is not None and last.fingerprint == mark and last.as_of == today:
            return {"status": "unchanged", "checked": checked, "run_id": str(last.id)}
        if (last.id if last is not None else None) != read_after:
            return {"status": "overtaken"}
        now = utcnow()
        run = OpinionRun(
            business_id=business_id, trigger=trigger[:20], fingerprint=mark, as_of=today, opinions=len(drafts)
        )
        session.add(run)
        await session.flush()
        current = {o.slot: o for o in (await session.scalars(select(Opinion).where(Opinion.status == "current"))).all()}
        fresh: list[Opinion] = []
        for slot, standing in current.items():
            again = next((x for x in drafts if x.slot == slot), None)
            if again is not None and _same(standing, again):
                # the same opinion again: its wording and its claim stand as first said; the why is kept fresh
                standing.confirmed_at, standing.rank, standing.reason = now, again.rank, again.reason[:800]
                standing.detail = {**again.detail(), "claim": (standing.detail or {}).get("claim")}
                continue
            standing.status, standing.replaced_at = "replaced", now
        await session.flush()  # the old ones leave their slots before the new ones take them
        for new in drafts:
            old = current.get(new.slot)
            if old is not None and old.status == "current":
                continue
            row = Opinion(
                business_id=business_id,
                slot=new.slot,
                rank=new.rank,
                level=new.level,
                say=new.say[:600],
                reason=new.reason[:800],
                trust=new.trust,
                detail=new.detail(),
                action=new.action,
                trigger=trigger[:20],
                run_id=run.id,
                as_of=today,
                confirmed_at=now,
                check_on=new.check_on if new.claim else None,
                outcome="open" if new.claim else "none",
            )
            session.add(row)
            fresh.append(row)
            told = new.slot == "outside"  # that notice went out when the news itself was told
            if new.level == "warning" and not told and (old is None or old.level != "warning"):
                await notify(
                    session,
                    business_id,
                    kind="strategy.opinion",
                    level="warning",
                    title=new.say[:200],
                    body=f"{new.reason} An estimate from your own records, not professional advice.",
                    link="/what-if",
                )
        run.changed = len(fresh)
        await session.flush()
        await append(
            session,
            business_id=business_id,
            type="strategy.opinions.refreshed",
            actor=AGENT,
            subject=("opinion_run", run.id),
            data={"run_id": str(run.id), "trigger": trigger[:20], "opinions": len(drafts), "changed": len(fresh)},
        )
        return {
            "status": "refreshed",
            "run_id": str(run.id),
            "opinions": len(drafts),
            "changed": len(fresh),
            "checked": checked,
        }


async def _last_run(session: AsyncSession) -> OpinionRun | None:
    return (await session.scalars(select(OpinionRun).order_by(OpinionRun.created_at.desc()).limit(1))).first()


# ---------------------------------------------------------------- the schedule: fan out, nothing more


@periodic("strategy.opinions.schedule", every=timedelta(hours=6))
async def schedule(services: Services, now: datetime) -> None:
    """One small job per active business, once per local day. This never does a business's work itself."""
    async with services.db.session() as session:
        rows = (await session.execute(select(Business.id, Business.timezone).where(Business.status == "active"))).all()
        for business_id, tz in rows:
            await enqueue(
                session,
                "strategy.opinions.refresh",
                {"trigger": "daily"},
                business_id=business_id,
                idempotency_key=f"opinions:{business_id}:{today_in(tz).isoformat()}",
            )


@job("strategy.opinions.refresh", max_attempts=3, timeout_s=300, priority=80)
async def refresh_job(ctx: JobContext) -> dict[str, Any] | None:
    """What the business sells may have changed, and so may the world: that is looked at first. A page that can't be
    read or a source that is down never keeps the opinions waiting."""
    business_id = ctx.require_business()
    try:
        await outside.look(ctx.services, business_id)
    except Exception as exc:
        log.warning("outside.look_failed", business_id=str(business_id), error=type(exc).__name__)
    return await refresh(ctx.services, business_id, trigger=str(ctx.payload.get("trigger") or "daily"))


async def queue_look(session: AsyncSession, business_id: uuid.UUID, trigger: str, *, wait_s: int = 0) -> bool:
    """Queue one look for a business. Several asks inside the same ten minutes make one job."""
    now = utcnow()
    bucket = int(now.timestamp() // 600)
    queued = await enqueue(
        session,
        "strategy.opinions.refresh",
        {"trigger": trigger},
        business_id=business_id,
        run_at=now + timedelta(seconds=wait_s) if wait_s else None,
        idempotency_key=f"opinions:{business_id}:{trigger}:{bucket}",
    )
    return queued is not None


def _when_it_changes(event_type: str, trigger: str, when: Callable[[dict[str, Any]], bool] | None = None) -> None:
    @on(event_type, f"strategy.opinions_on_{event_type.replace('.', '_')}", when=when)
    async def look_again(ctx: BusContext) -> dict[str, Any] | None:
        async with ctx.services.db.tenant(ctx.business_id) as session:
            return {"queued": await queue_look(session, ctx.business_id, trigger, wait_s=120)}


# What changes the answer is worth a fresh look at once, whichever department it happens in; everything else the daily
# look picks up. Not on every new contact: an import would queue thousands of looks. Looks for one reason inside ten
# minutes are one look.
_when_it_changes("gtm.goal.created", "goal")
_when_it_changes("gtm.goal.changed", "goal")
_when_it_changes("gtm.campaign.changed", "campaign")
_when_it_changes("gtm.deal.changed", "sales", lambda d: d.get("status") in ("won", "lost"))
_when_it_changes("finance.invoice.paid", "money")
_when_it_changes("finance.bill.created", "money")
_when_it_changes("finance.subscription.changed", "money")
_when_it_changes("people.payroll.approved", "people")
_when_it_changes("people.employee.hired", "people")
_when_it_changes("people.employee.leaving", "people")
_when_it_changes("legal.contract.signed", "contract")
_when_it_changes("ops.milestone.completed", "work")
_when_it_changes("strategy.price.changed", "price")
_when_it_changes("strategy.outside.answered", "outside")
_when_it_changes("gtm.brand_book.approved", "sells")
_when_it_changes("product.site.changed", "sells", lambda d: d.get("change") == "published")


# ---------------------------------------------------------------- what the screens read


def view(o: Opinion) -> dict[str, Any]:
    d = o.detail or {}
    return {
        "id": str(o.id),
        "key": o.slot,
        "level": o.level,
        "say": o.say,
        "reason": o.reason,
        "trust": o.trust,
        "trust_reason": d.get("trust_reason", ""),
        "based_on": d.get("based_on", []),
        "missing": d.get("missing", []),
        "rests_on": d.get("rests_on", []),
        "action": o.action or None,
        "trigger": o.trigger,
        "status": o.status,
        "as_of": o.as_of.isoformat(),
        "confirmed_at": o.confirmed_at.isoformat(),
        "replaced_at": o.replaced_at.isoformat() if o.replaced_at else None,
        "check_on": o.check_on.isoformat() if o.check_on else None,
        "outcome": o.outcome,
        "outcome_note": o.outcome_note,
        "checked_at": o.checked_at.isoformat() if o.checked_at else None,
    }


async def current(session: AsyncSession) -> dict[str, Any]:
    """The opinions that stand today (three at most), when the numbers were last looked at, and the track record."""
    rows = (
        await session.scalars(select(Opinion).where(Opinion.status == "current").order_by(Opinion.rank, Opinion.slot))
    ).all()
    last = await _last_run(session)
    tally = select(Opinion.outcome, func.count()).where(Opinion.outcome.in_(("held", "missed")))
    counts = {str(k): int(n) for k, n in (await session.execute(tally.group_by(Opinion.outcome))).all()}
    held, missed = int(counts.get("held", 0)), int(counts.get("missed", 0))
    return {
        "label": LABEL,
        "opinions": [view(o) for o in rows[:MAX_SHOWN]],
        "looked_at": last.checked_at.isoformat() if last else None,
        "changed_at": last.created_at.isoformat() if last else None,
        "set_off_by": last.trigger if last else None,
        "track": {"checked": held + missed, "held": held},
    }


async def earlier(session: AsyncSession, *, cursor: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """Opinions that were replaced, newest first, each with how it held up once its date had passed."""
    size = clamp_limit(limit)
    stmt = select(Opinion).where(Opinion.status == "replaced")
    if cursor:
        ts, row_id = decode_cursor(cursor)
        stmt = stmt.where(or_(Opinion.created_at < ts, (Opinion.created_at == ts) & (Opinion.id < row_id)))
    rows = (await session.scalars(stmt.order_by(Opinion.created_at.desc(), Opinion.id.desc()).limit(size + 1))).all()
    page = rows[:size]
    more = len(rows) > size
    return {
        "items": [view(o) for o in page],
        "next_cursor": encode_cursor(page[-1].created_at, page[-1].id) if more and page else None,
    }
