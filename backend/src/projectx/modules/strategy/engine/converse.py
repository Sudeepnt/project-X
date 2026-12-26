"""Simulation engine, step 7: ask in plain words; a model reads the question and may reword the answer, code decides.

What a model does here, and nothing else:
1. Read: turn "what if I hire two salespeople and raise prices 10%?" into a `Draft` of settings.
2. Reword: say the finished card more warmly.

What code does:
- Checks the draft against the allowed ranges and against the data: a change to a driver the business has never
  measured is refused with a question, not applied. Prices, hires and ad spend are turned into driver changes by
  fixed rules written below, and every rule that rests on a guess (price elasticity, what a salesperson adds) is
  named on the card as an assumption.
- Runs the engine and writes the numbers. A reworded card is only used if every figure in it appears in the
  original; if the model adds, drops into or changes a figure, the original wording is used instead.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Callable
from typing import Any, cast

from pydantic import BaseModel, Field, ValidationError

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.money import per_whole
from projectx.kernel.time import today_in
from projectx.modules.strategy import ask as legacy
from projectx.modules.strategy.engine import campaigns as camp
from projectx.modules.strategy.engine import run as engine_run
from projectx.modules.strategy.engine.drivers import DriverSet
from projectx.modules.strategy.engine.montecarlo import WEEKS_PER_MONTH, Goal, Levers, Spec, Start
from projectx.modules.strategy.models import SimulationRun
from projectx.services import Services
from projectx.spine.gateway.contracts import ChatMessage, GatewayError, ModelRequest
from projectx.spine.gateway.offline import offline_generator
from projectx.spine.ledger.service import Actor, append
from projectx.spine.tenancy.models import Business

# Stated guesses, not measurements. Each one is shown on the card whenever it is used.
PRICE_ELASTICITY = -0.5  # 10% dearer, 5% fewer deals won
SALES_HIRE_DEALS_PER_MONTH = 1.0
SALES_HIRE_RAMP_MONTHS = 3


class Hire(BaseModel):
    role: str = Field(default="", max_length=60)
    count: int = Field(default=1, ge=1, le=50)
    monthly_cost_minor: int = Field(default=0, ge=0, le=10**12)
    start_month: int = Field(default=1, ge=1, le=36)


class CampaignDraft(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="a campaign or channel, as the business names it")
    scale: float = Field(default=1.0, ge=0.0, le=10.0, description="0 stops it, 0.5 halves it, 2 doubles it")
    extra_spend_monthly_minor: int = Field(default=0, ge=0, le=10**12, description="more ad money a month on it")


class Draft(BaseModel):
    understood: str = Field(description="One sentence: what the person wants to know")
    clarify: str = Field(default="", description="A short question if the numbers can't be worked out; else empty")
    months: int = Field(default=12, ge=1, le=36)
    price_change_pct: float = Field(default=0.0, ge=-90, le=500)
    more_leads_pct: float = Field(default=0.0, ge=-100, le=1000, description="more or fewer new leads")
    churn_change_pct: float = Field(default=0.0, ge=-100, le=1000)
    hires: list[Hire] = Field(default_factory=list, max_length=20)
    marketing_monthly_minor: int = Field(default=0, ge=0, le=10**12)
    cost_cut_monthly_minor: int = Field(default=0, ge=0, le=10**12)
    cash_injection_minor: int = Field(default=0, ge=0, le=10**13)
    goals: list[Goal] = Field(default_factory=list, max_length=10)
    campaigns: list[CampaignDraft] = Field(default_factory=list, max_length=10)


class Reworded(BaseModel):
    text: str = Field(max_length=4000)


# ---------------------------------------------------------------- code turns a draft into a checked question


def which(name: str, sources: dict[str, camp.Source]) -> camp.Source | None:
    """The campaign or channel a name means: the same name, else the only one whose name contains it, or the
    reverse."""
    wanted = name.strip().lower().removesuffix(" campaign").strip()
    same = [s for s in sources.values() if s.name.lower() == wanted or s.key.split(":", 1)[1] == wanted]
    if len(same) == 1:
        return same[0]
    near = [s for s in sources.values() if wanted in s.name.lower() or s.name.lower() in wanted]
    return near[0] if len(near) == 1 else None


def to_spec(
    draft: Draft, ds: DriverSet, sources: dict[str, camp.Source] | None = None, goal: Goal | None = None
) -> tuple[Spec | None, str]:
    """The question as settings, or (None, what to ask the person) when it can't be done honestly. `goal` is the
    active growth goal: a question about campaigns that names no target is checked against it."""
    changes: list[camp.CampaignChange] = []
    for c in draft.campaigns:
        src = which(c.name, sources or {})
        if src is None:
            names = ", ".join(s.name for s in (sources or {}).values()) or "none yet"
            return None, (
                f"There's nothing on record for '{c.name}': a campaign or channel that hasn't run yet has nothing "
                f"measured to go on. On record: {names}."
            )
        changes.append(
            camp.CampaignChange(source=src.key, scale=c.scale, extra_spend_monthly_minor=c.extra_spend_monthly_minor)
        )

    def measured(key: str) -> bool:
        d = ds.drivers.get(key)
        return d is not None and d.distribution is not None

    factors: dict[str, float] = {}
    notes: list[str] = []
    extra_cost = -draft.cost_cut_monthly_minor
    extra_leads = 0.0
    extra_won = 0.0
    ramp = 0
    from_month = 1
    if draft.price_change_pct:
        pct = draft.price_change_pct / 100
        for key in ("one_time_deal_size", "retainer_monthly_fee"):
            if measured(key):
                factors[key] = 1 + pct
        if not any(measured(k) for k in ("one_time_deal_size", "retainer_monthly_fee")):
            return None, "There's no record of won deals yet, so I can't say what a price change would do."
        if measured("win_rate"):
            factors["win_rate"] = max(0.0, 1 + PRICE_ELASTICITY * pct)
            notes.append(
                "Assumed, not measured: every 10% on price changes the deals won by "
                f"{abs(PRICE_ELASTICITY) * 10:.0f}% the other way."
            )
    if draft.more_leads_pct:
        factors["leads_per_week"] = max(0.0, 1 + draft.more_leads_pct / 100)
    if draft.churn_change_pct:
        if not measured("retainer_churn_monthly"):
            return None, "There's no record of retainers cancelling yet, so I can't say what changing that would do."
        factors["retainer_churn_monthly"] = max(0.0, 1 + draft.churn_change_pct / 100)
    if draft.hires:
        from_month = min(h.start_month for h in draft.hires)
        extra_cost += sum(h.count * h.monthly_cost_minor for h in draft.hires)
        sellers = sum(h.count for h in draft.hires if "sales" in h.role.lower())
        if sellers:
            extra_won += sellers * SALES_HIRE_DEALS_PER_MONTH
            ramp = SALES_HIRE_RAMP_MONTHS
            notes.append(
                f"Assumed, not measured: a salesperson reaches {SALES_HIRE_DEALS_PER_MONTH:g} extra won deal a month "
                f"after {SALES_HIRE_RAMP_MONTHS} months."
            )
        if len({h.start_month for h in draft.hires}) > 1:
            notes.append(f"All the changes are taken to start in month {from_month}, the earliest hire.")
    if draft.marketing_monthly_minor:
        cpl = ds.drivers.get("cost_per_lead")
        if cpl is None or cpl.distribution is None:
            return None, "There's no record yet of what an ad lead costs you, so I can't say what that spend would buy."
        per_lead = float(cpl.distribution.params["value"])
        extra_leads += draft.marketing_monthly_minor / per_lead / WEEKS_PER_MONTH
        extra_cost += draft.marketing_monthly_minor
        notes.append("Assumed: more ad spend keeps buying leads at today's cost per lead, with no diminishing returns.")
    cleared = [k for k in factors if not measured(k)]
    if cleared:
        names = ", ".join(k.replace("_", " ") for k in cleared)
        return None, f"There's no data yet on {names}, so I can't change it."
    goals = list(draft.goals)
    if changes and not goals and goal is not None:
        goals = [goal]
    asks_survival = not goals and not factors and not extra_cost and not draft.cash_injection_minor and not changes
    if asks_survival and measured("cash_on_hand"):
        goals = [Goal(kind="cash_floor", target=0, by_month=draft.months, label="Never run out of cash")]
    if not (goals or factors or extra_cost or extra_leads or extra_won or draft.cash_injection_minor or changes):
        return None, draft.clarify or "What would you change, or which target should I check?"
    try:
        spec = Spec(
            months=draft.months,
            levers=Levers(
                factors=factors,
                from_month=from_month,
                extra_monthly_cost_minor=extra_cost,
                extra_leads_per_week=extra_leads,
                extra_won_deals_per_month=extra_won,
                ramp_months=ramp,
                cash_injection_minor=draft.cash_injection_minor,
            ),
            goals=goals,
            assumptions=notes,
        )
    except ValidationError as exc:
        return None, f"Those settings are out of range: {exc.errors()[0]['msg']}"
    if changes:
        return camp.apply_changes(spec, changes, sources or {}, ds)
    return spec, ""


# ---------------------------------------------------------------- figures must survive rewording

_FIGURE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def figures(text: str) -> set[str]:
    out = set()
    for m in _FIGURE.findall(text):
        n = m.replace(",", "")
        out.add(n[:-2] if n.endswith(".0") else n)
    return out


def safe_wording(original: str, candidate: str) -> str:
    """The reworded text if it uses only the original's figures; otherwise the original."""
    text = candidate.strip()
    if not text or not figures(text) <= figures(original):
        return original
    return text


# ---------------------------------------------------------------- offline: no model needed for the plain cases


_FUNNEL_GOAL = re.compile(  # "10 more leads a week" is a change, not a target: a rate is left to the change reader
    r"(\d[\d,]*)\s+(?:new\s+|more\s+)?(subscribers?|sign-?ups?|leads?)\b(?!\s*(?:a|per|each|every)\s+(?:day|week|month))"
)


def _funnel_goals(text: str, months: int) -> list[dict[str, Any]]:
    """ "600 new subscribers by March", "200 leads in 3 months": a count of people, not an amount of money."""
    out = []
    for number, word in _FUNNEL_GOAL.findall(text.lower()):
        kind = "new_leads" if word.startswith("lead") else "new_subscribers"
        label = "New leads" if kind == "new_leads" else "New subscribers"
        out.append({"kind": kind, "target": float(number.replace(",", "")), "by_month": months, "label": label})
    return out


_MORE_LEADS = re.compile(
    r"(\d+(?:\.\d+)?)\s*%\s*(more|fewer|less)\s+(?:new\s+)?(?:leads?|subscribers?|sign-?ups?|contacts?|traffic)"
)


def _more_leads_pct(text: str) -> float:
    """ "30% more leads", "10% fewer sign-ups": a change to how many new contacts come in."""
    m = _MORE_LEADS.search(text.lower())
    if m is None:
        return 0.0
    return float(m.group(1)) * (1 if m.group(2) == "more" else -1)


_SCALE_WORDS = (
    (r"\b(?:stop|stopped|stopping|pause|paused|end|ended|drop|kill|cancel|switch off|turn off)\b", 0.0),
    (r"\b(?:double|doubled|doubling|twice)\b", 2.0),
    (r"\b(?:triple|tripled|tripling)\b", 3.0),
    (r"\b(?:halve|halved|halving|half)\b", 0.5),
)
_CLAUSE = re.compile(r".*(?:[?!;]|\.(?!\d)|,\s| and | but | or )")  # "20,000" and "1.5" are numbers, not breaks
_SPEND_INTO = re.compile(
    r"(?:put|spend|add|invest)\w*\s+" + legacy._AMOUNT + r"\s*(?:more\s+)?(?:a month\s+|per month\s+|monthly\s+)?"
    r"(?:more\s+)?(?:on|into|in|to)\s+(?:the\s+|our\s+)?$"
)


_NEW_CAMPAIGN = re.compile(
    r"\b(?:start|launch|begin|try|run|add)\w*\s+(?:a\s+|an\s+|the\s+)?(?:new\s+)?([\w-]+(?:\s[\w-]+)?)\s+campaign"
)


def _campaign_changes(text: str, names: list[str], currency: str) -> list[dict[str, Any]]:
    """Changes to the campaigns or channels the business has, read from the words just before each one's name. A new
    campaign is passed on by its name too, so that the answer can say there is nothing measured for it."""
    low = text.lower()
    out: list[dict[str, Any]] = []
    taken: list[tuple[int, int]] = []
    known = [n.lower() for n in names]
    for new in _NEW_CAMPAIGN.finditer(low):
        wanted = new.group(1).strip()
        if not any(wanted in k or k in wanted for k in known):
            out.append({"name": wanted, "scale": 1.0, "extra_spend_monthly_minor": 0})
    for name in sorted(names, key=len, reverse=True):  # "Instagram ads" before "Instagram"
        aliases = ["twitter", "on x"] if name.lower().startswith("x (") else [name.lower()]
        for alias in aliases:
            m = re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", low)
            if m is None or any(a < m.end() and m.start() < b for a, b in taken):
                continue
            taken.append(m.span())
            before = _CLAUSE.sub("", low[max(0, m.start() - 80) : m.start()])
            scale, spend = 1.0, 0
            for pattern, value in _SCALE_WORDS:
                if re.search(pattern, before):
                    scale = value
            if pct := re.search(r"(\d+(?:\.\d+)?)\s*%\s*(more|less|fewer)", before):
                scale = 1 + float(pct.group(1)) / 100 * (1 if pct.group(2) == "more" else -1)
            after = re.split(r"[?!;]|\.(?!\d)|,\s| and | but | or ", low[m.end() : m.end() + 40])[0]
            if re.search(r"\b(?:cut|reduce|lower|shrink|scale back)\b", before):  # "cut TikTok by half / by 30%"
                if re.search(r"\b(?:by|in) half\b", after):
                    scale = 0.5
                elif by := re.search(r"\bby (\d+(?:\.\d+)?)\s*%", after):
                    scale = 1 - float(by.group(1)) / 100
            elif re.search(r"\b(?:grow|raise|increase|scale up|boost)\b", before) and (
                by := re.search(r"\bby (\d+(?:\.\d+)?)\s*%", after)
            ):
                scale = 1 + float(by.group(1)) / 100
            if re.search(r"\btwice as\b", after):  # "run Instagram twice as hard"
                scale = 2.0
            elif re.search(r"\bhalf as\b", after):
                scale = 0.5
            if money := _SPEND_INTO.search(before):
                spend, scale = legacy._minor(money.group(1), money.group(2), currency), 1.0
            if scale != 1.0 or spend:
                out.append({"name": name, "scale": max(scale, 0.0), "extra_spend_monthly_minor": spend})
            break
    return out


@offline_generator("strategy.engine.ask")
def _offline_ask(req: ModelRequest) -> dict[str, Any]:
    old = cast(dict[str, Any], legacy._offline(req))
    currency = str(req.context.get("currency") or "")
    q, s = old["question"], old["question"]["scenario"]
    funnel = _funnel_goals(str(req.context.get("text", "")), q["months"])
    more = _more_leads_pct(str(req.context.get("text", "")))
    changes = _campaign_changes(str(req.context.get("text", "")), list(req.context.get("campaigns") or []), currency)
    counted = {g["target"] for g in funnel}
    money_goals = [  # the plain reader takes "reach 600" for money; a number followed by people is a count instead
        {"kind": g["kind"], "target": g["target_minor"], "by_month": g["by_month"], "label": g["label"]}
        for g in q["goals"]
        if g["target_minor"] / per_whole(currency) not in counted
    ]
    return {
        "understood": old["understood"],
        "clarify": old["clarify"],
        "months": q["months"],
        "price_change_pct": s["price_change_pct"],
        "more_leads_pct": more or s["deal_flow_change_pct"],
        "churn_change_pct": s["churn_change_pct"],
        "hires": [
            {
                "role": "sales" if h.get("adds_deals_per_month") else "other",
                "count": 1,
                "monthly_cost_minor": h["monthly_cost_minor"],
                "start_month": h.get("start_month", 1),
            }
            for h in s["hires"]
        ],
        # money put into a named campaign is that campaign's, not more marketing in general
        "marketing_monthly_minor": 0
        if any(c["extra_spend_monthly_minor"] for c in changes)
        else s["marketing_monthly_minor"],
        "cost_cut_monthly_minor": s["cost_cut_monthly_minor"],
        "cash_injection_minor": s["cash_injection_minor"],
        "goals": [*money_goals, *funnel],
        "campaigns": changes,
    }


@offline_generator("strategy.engine.explain")
def _offline_explain(req: ModelRequest) -> dict[str, Any]:
    return {"text": " ".join(str(x) for x in req.context.get("lines", []))}


_SYSTEM = """You turn a founder's what-if question into settings for a business simulation. Today is {today}. The
business's currency is {currency}; amounts are in minor units (1 {currency} = {whole}). "Lakh" is 100,000 and "crore" is
10,000,000 in major units. "by March" means the number of months from now until the end of that month.
Only set what the question changes; leave everything else at zero. Do not invent numbers the person did not give.
Goals: revenue_total, monthly_revenue, mrr, profit_total, deals_won (a count), cash_floor (never below an amount),
new_subscribers and new_leads (counts of people, not money).
Campaigns and channels this business has: {sources}. To ask about one, add it to campaigns by that name: scale 0
stops it, 0.5 halves it, 2 doubles it; extra_spend_monthly_minor is more ad money a month on it."""

_EXPLAIN = """Reword these lines about a business forecast so they read warmly and plainly for a busy founder.
Keep every figure exactly as written. Do not add any figure, estimate or advice."""


# ---------------------------------------------------------------- the whole path


async def ask(services: Services, business_id: uuid.UUID, user_id: uuid.UUID | None, text: str) -> dict[str, Any]:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        assert business is not None
        today, currency = today_in(business.timezone), business.currency
        loaded = await engine_run.load(session, business)
        goal, _ = await engine_run.active_goal(session, business)
    ds = loaded.ds
    sources = camp.measure(loaded.history, ds.as_of)
    names = [s.name for s in sources.values()]
    try:
        draft = (
            await services.gateway.run(
                business_id,
                ModelRequest(
                    task="strategy.engine.ask",
                    system=_SYSTEM.format(
                        today=today.isoformat(),
                        currency=currency,
                        whole=per_whole(currency),
                        sources=", ".join(names) or "none yet",
                    ),
                    messages=[ChatMessage("user", text[:2000])],
                    output_schema=Draft,
                    max_tokens=1200,
                    rung="small",
                    max_rung="mid",
                    context={"text": text, "today": today.isoformat(), "campaigns": names, "currency": currency},
                ),
            )
        ).parsed_as(Draft)
    except (GatewayError, ValidationError) as exc:
        raise ValidationFailed(f"Couldn't read that question: {exc}") from exc
    spec, reply = to_spec(draft, ds, sources, goal)
    if spec is None:
        return {"status": "asked", "understood": draft.understood, "reply": reply}
    return await run(services, business_id, user_id, spec, asked=text, understood=draft.understood, reword=True)


async def run(
    services: Services,
    business_id: uuid.UUID,
    user_id: uuid.UUID | None,
    spec: Spec,
    *,
    asked: str = "",
    understood: str = "",
    reword: bool = False,
    start_change: Callable[[Start], Start] | None = None,
    loaded: engine_run.Loaded | None = None,
) -> dict[str, Any]:
    """`start_change` is for a question about where the business stands today (its biggest customer leaving): the
    futures begin from the changed position, and are set beside the futures from today's. `loaded` is the business's
    numbers when the caller has just read them, so they are not read twice."""
    if loaded is None:
        async with services.db.tenant(business_id) as session:
            business = await session.get(Business, business_id)
            assert business is not None
            loaded = await engine_run.load(session, business)
    after = start_change(loaded.start) if start_change else None
    out = await asyncio.to_thread(
        engine_run.analyze, loaded.ds, after or loaded.start, spec, flagged=loaded.flagged, history=loaded.history
    )
    compared = await asyncio.to_thread(engine_run.compare, loaded.ds, loaded.start, spec, loaded.history, after)
    if compared is not None and out["result"]["status"] == "ok":
        out["compared"] = compared
        out["card"]["lines"].insert(1, compared["text"])
    lines: list[str] = out["card"]["lines"]
    summary = " ".join(lines)
    if reword and out["result"]["status"] == "ok":
        summary = await _reword(services, business_id, lines)
    out["card"]["summary"] = summary
    async with services.db.tenant(business_id) as session:
        row = SimulationRun(
            business_id=business_id,
            asked=(asked or understood)[:2000],
            question=spec.model_dump(),
            result={"engine": "v2", **out},
            summary=summary[:2000],
            created_by=user_id,
        )
        session.add(row)
        await session.flush()
        run_id = row.id
        await append(
            session,
            business_id=business_id,
            type="strategy.simulation.asked",
            actor=Actor.user(user_id) if user_id else Actor.agent("strategy"),
            subject=("simulation", run_id),
            data={"run_id": str(run_id)},
        )
    return {"status": "done", "id": str(run_id), "understood": understood, "summary": summary, **out}


async def _reword(services: Services, business_id: uuid.UUID, lines: list[str]) -> str:
    original = " ".join(lines)
    try:
        said = (
            await services.gateway.run(
                business_id,
                ModelRequest(
                    task="strategy.engine.explain",
                    system=_EXPLAIN,
                    messages=[ChatMessage("user", "\n".join(lines))],
                    output_schema=Reworded,
                    max_tokens=900,
                    rung="small",
                    max_rung="small",
                    context={"lines": lines},
                ),
            )
        ).parsed_as(Reworded)
    except (GatewayError, ValidationError):
        return original
    return safe_wording(original, said.text)
