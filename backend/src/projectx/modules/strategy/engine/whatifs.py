"""The things that can be simulated: one small registry, each entry added by the department that owns the numbers.

A what-if is a few fields a question can fill in ("prices up 10%", "two hires at 40,000 a month from March") and
the code that turns those fields into the engine's own settings, or says plainly why it can't and what would have to
be on record first. A new department brings its own what-ifs by calling `register(WhatIf(...))` from its module; the
form the reading model fills in, the plain reader used with no model, the list of ideas on screen and the answer's
"what I ran" line all come from this registry, so nothing else has to change.

Two rules every entry keeps:
- It never invents a figure. A number that is needed and was not given (what a hire costs) becomes a question back.
  When the fields came from a model, every figure in them must also be in the person's own words (`grounded`).
- It only changes what has been measured. A driver with no data is refused, with what to record.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any, Literal, cast

from pydantic import BaseModel, Field, ValidationError, create_model

from projectx.kernel.money import per_whole
from projectx.modules.strategy import ask as legacy
from projectx.modules.strategy.engine import campaigns as camp
from projectx.modules.strategy.engine import card as cards
from projectx.modules.strategy.engine import converse
from projectx.modules.strategy.engine.drivers import DriverSet
from projectx.modules.strategy.engine.history import History
from projectx.modules.strategy.engine.montecarlo import (
    CASH_NEEDS,
    COUNT_KINDS,
    FUNNEL,
    LEVERS,
    WEEKS_PER_MONTH,
    Goal,
    GoalKind,
    Levers,
    Spec,
    Start,
)
from projectx.spine.gateway.contracts import ModelRequest
from projectx.spine.world import work as works

# What to put on record for each number the engine can be missing, in plain words.
RECORD: dict[str, str] = {
    "leads_per_week": "New contacts coming in (add them, or connect a form or a channel)",
    "qualify_rate": "New contacts old enough to see how many turn into deals",
    "win_rate": "Deals marked won or lost",
    "one_time_deal_size": "Won deals with their value",
    "retainer_share": "Won deals, so it can be seen how many repeat every month",
    "retainer_monthly_fee": "A retainer or subscription with its monthly fee",
    "retainer_churn_monthly": "At least a month of retainers or subscriptions on record, to see how many cancel",
    "monthly_costs": "Costs in the books (at least one month of expenses)",
    "paid_on_time_rate": "Paid invoices that had a due date",
    "days_to_get_paid": "Paid invoices",
    "cash_on_hand": "The cash or bank balance in the books",
    "cost_per_lead": "Ad spend together with the leads the ads brought",
    "reach_subscriber": "New contacts at least a week old, to see how many subscribe",
    "reach_lead": "New contacts at least a week old, to see how many become leads",
}


def to_record(keys: list[str]) -> list[str]:
    """What is missing, as a short list of what to record. A driver's key becomes its plain line; anything else is
    already a sentence."""
    return list(dict.fromkeys(RECORD.get(k) or (k if " " in k else cards._label(k)) for k in keys))


class Cannot(Exception):
    """This can't be simulated honestly. `missing` is what would have to be on record; `ask_back` means the person
    only has to tell us one more thing."""

    def __init__(self, reply: str, missing: list[str] | None = None, *, ask_back: bool = False) -> None:
        super().__init__(reply)
        self.reply = reply
        self.missing = missing or []
        self.ask_back = ask_back


@dataclass
class World:
    """What code knows about the business when it turns a reading into a run. Nothing in it names a person."""

    ds: DriverSet
    start: Start
    history: History
    sources: dict[str, camp.Source]
    goal: Goal | None  # the active growth goal, as the engine scores it
    currency: str
    today: date
    mix: dict[str, float] = field(default_factory=dict)  # kind of work -> its share of the money won in a year

    def measured(self, key: str) -> bool:
        d = self.ds.drivers.get(key)
        return d is not None and d.distribution is not None


@dataclass
class Plan:
    """One question as the engine will run it, built up by each what-if in turn."""

    months: int = 0  # 0: the question didn't say
    factors: dict[str, float] = field(default_factory=dict)
    from_month: int = 1
    extra_cost: int = 0
    extra_leads: float = 0.0
    extra_won: float = 0.0
    ramp: int = 0
    cash_injection: int = 0
    goals: list[Goal] = field(default_factory=list)
    campaign_changes: list[camp.CampaignChange] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # the guesses, carried onto the card
    ran: list[str] = field(default_factory=list)  # "what I ran", written by code
    kinds: list[str] = field(default_factory=list)
    guess: str = ""  # what nobody can measure yet and the answer hangs on: it is never trusted more than halfway
    start_change: Callable[[Start], Start] | None = None

    def factor(self, key: str, by: float) -> None:
        self.factors[key] = max(0.0, self.factors.get(key, 1.0) * by)


@dataclass(frozen=True)
class WhatIf:
    key: str  # the name of its part of the form
    owner: str  # the department that owns the numbers: gtm, finance, people, ops, strategy
    title: str  # plain words, shown as an idea
    example: str  # a question to try
    hint: str  # one line for the reading model: when to fill this in, and how
    params: type[BaseModel]
    apply: Callable[[Any, Plan, World, str | None], None]  # the last argument: the person's words (None: a button)
    rules: Callable[[str, dict[str, Any]], dict[str, Any] | None] | None = None  # the plain reader, no model


_WHATIFS: dict[str, WhatIf] = {}


def register(w: WhatIf) -> WhatIf:
    if w.key in _WHATIFS and _WHATIFS[w.key] != w:
        raise ValueError(f"what-if {w.key!r} registered twice")
    if w.key in ("months", "about"):
        raise ValueError(f"{w.key!r} is a field of the form itself")
    _WHATIFS[w.key] = w
    _FORM.clear()
    return w


def whatifs() -> list[WhatIf]:
    return list(_WHATIFS.values())


def ideas() -> list[dict[str, str]]:
    """The registry as a person sees it: what can be asked, with one question to try for each."""
    return [{"key": w.key, "title": w.title, "example": w.example, "area": w.owner} for w in whatifs()]


_FORM: dict[int, type[BaseModel]] = {}


def form() -> type[BaseModel]:
    """The form a question is read into: one optional part per registered what-if."""
    if len(_WHATIFS) not in _FORM:
        parts: dict[str, Any] = {w.key: (w.params | None, Field(default=None, description=w.hint)) for w in whatifs()}
        _FORM[len(_WHATIFS)] = cast(Any, create_model)(
            "WhatIfReading",
            months=(
                int,
                Field(default=0, ge=0, le=36, description="months to look ahead; 0 if the question doesn't say"),
            ),
            about=(str, Field(default="", max_length=200, description="if no part fits: what the question is about")),
            **parts,
        )
    return _FORM[len(_WHATIFS)]


# ---------------------------------------------------------------- figures must be the person's own

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ONE_IN = re.compile(r"\b(\d{1,2}) (?:in|out of) (\d{1,3})\b")
_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "twelve": 12, "twenty": 20, "double": 2, "twice": 2, "triple": 3, "half": 5, "halve": 5,
    "quarter": 25, "third": 33,
}  # fmt: skip


def _sig(value: float) -> str:
    """A number as its significant digits: 40,000 and 4,000,000 (the same amount in minor units) both read "4"."""
    digits = f"{abs(value):.4f}".replace(".", "").lstrip("0").rstrip("0")
    return digits or "0"


def grounded(value: float, text: str | None) -> bool:
    """Is this figure in the person's own words? (None: the settings came from a button, not from a reading.)"""
    if text is None or not value:
        return True
    low = text.lower()
    said = {_sig(float(n.replace(",", ""))) for n in _NUMBER.findall(low)}
    said |= {_sig(v) for w, v in _WORDS.items() if re.search(rf"\b{w}\b", low)}
    said |= {_sig(int(a) / int(b) * 100) for a, b in _ONE_IN.findall(low) if int(b)}
    return _sig(value) in said


def _need(value: float, text: str | None, what: str) -> None:
    if not grounded(value, text):
        raise Cannot(
            f"I read {what} into that, but the figure isn't in your question. Tell me the number you mean.",
            ask_back=True,
        )


def _money(minor: float, currency: str) -> str:
    return cards.money(minor, currency)


def _pct(p: float) -> str:
    return f"{abs(p):g}% {'more' if p > 0 else 'fewer'}"


# ---------------------------------------------------------------- the what-ifs the engine can already do


class GoalItem(BaseModel):
    kind: GoalKind
    target: float = Field(description="money kinds in minor units; deals and people are counts")
    by_month: int = Field(default=0, ge=0, le=36, description="months from now; 0 if not said")


class GoalAsk(BaseModel):
    items: list[GoalItem] = Field(min_length=1, max_length=5)


def _goal(p: GoalAsk, plan: Plan, w: World, text: str | None) -> None:
    for g in p.items:
        counted = g.kind in COUNT_KINDS
        _need(g.target if counted else g.target / 100, text, "a target")
        by = g.by_month or plan.months or 12
        if counted:
            label = f"{g.target:,.0f} {cards.KIND_WORDS[g.kind]}"
        elif g.kind == "cash_floor":
            label = f"cash never below {_money(g.target, w.currency)}"
        else:
            label = f"{_money(g.target, w.currency)} in {cards.KIND_WORDS[g.kind]}"
        plan.goals.append(Goal(kind=g.kind, target=g.target, by_month=by, label=label[:120]))
        plan.ran.append(f"the chance of {label} within {by} month{'s' * (by != 1)}")


def _goal_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    flat = ctx["flat"]
    items = [{"kind": g["kind"], "target": g["target"], "by_month": g["by_month"]} for g in flat["goals"]]
    return {"items": items} if items else None


class LeadsAsk(BaseModel):
    change_pct: float = Field(ge=-100, le=900, description="30 for 30% more new leads or contacts, -20 for fewer")


def _leads(p: LeadsAsk, plan: Plan, w: World, text: str | None) -> None:
    if not w.measured("leads_per_week"):
        raise Cannot("There are no new contacts on record yet, so I can't change how many come in.", ["leads_per_week"])
    _need(p.change_pct, text, "a change in new leads")
    plan.factor("leads_per_week", 1 + p.change_pct / 100)
    plan.ran.append(f"{_pct(p.change_pct)} new leads")


def _leads_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    pct = ctx["flat"]["more_leads_pct"]
    return {"change_pct": pct} if pct else None


class CampaignItem(BaseModel):
    name: str = Field(default="", max_length=200, description="the campaign or channel, as the business names it")
    source: str = Field(default="", max_length=80, description="leave empty")
    all_ads: bool = Field(default=False, description='true when the question says "the ads" in general')
    scale: float = Field(default=1.0, ge=0.0, le=10.0, description="0 stops it, 0.5 halves it, 2 doubles it")
    extra_spend_monthly_minor: int = Field(default=0, ge=0, le=10**12, description="more ad money a month on it")


class CampaignAsk(BaseModel):
    changes: list[CampaignItem] = Field(min_length=1, max_length=10)


def _campaign(p: CampaignAsk, plan: Plan, w: World, text: str | None) -> None:
    if camp.leads_a_week(w.ds) is None:
        raise Cannot(
            "There are no new contacts on record yet, so there's nothing to measure a campaign against.",
            ["leads_per_week"],
        )
    for c in p.changes:
        if c.extra_spend_monthly_minor:
            _need(c.extra_spend_monthly_minor / per_whole(w.currency), text, "an amount of ad money")
        if c.scale not in (0.0, 0.5, 1.0, 2.0, 3.0):
            _need(abs(c.scale - 1) * 100, text, "a change to a campaign")
        if c.all_ads:
            paid = [s for s in w.sources.values() if s.kind == "campaign" and s.spend_per_month_minor > 0]
            if not paid:
                raise Cannot(
                    "There is no ad spend on record, so I can't say what changing the ads would do.", ["cost_per_lead"]
                )
            picked = paid
        else:
            src = w.sources.get(c.source) if c.source else converse.which(c.name, w.sources)
            if src is None:
                names = ", ".join(s.name for s in w.sources.values()) or "none yet"
                raise Cannot(
                    f"There's nothing on record for '{c.name or c.source}': a campaign or channel that hasn't run "
                    f"yet has nothing measured to go on. On record: {names}.",
                    [f"A campaign or channel called '{c.name or c.source}' that has brought in contacts"],
                )
            picked = [src]
        for src in picked:
            change = camp.CampaignChange(
                source=src.key, scale=c.scale, extra_spend_monthly_minor=c.extra_spend_monthly_minor
            )
            plan.campaign_changes.append(change)
            plan.ran.append(camp.describe(change, src, w.currency))


_ADS = re.compile(r"\b(?:the |our |my |all )?(?:ads|adverts?|advertising|ad spend|ad budget)\b")


def _campaign_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    changes = [dict(c) for c in ctx["flat"]["campaigns"]]
    low = text.lower()
    named = [str(c["name"]).lower() for c in changes]
    m = _ADS.search(low)
    if m and not any("ad" in n for n in named):
        before = converse._CLAUSE.sub("", low[max(0, m.start() - 60) : m.start()])
        scale = next((v for pattern, v in converse._SCALE_WORDS if re.search(pattern, before)), None)
        if scale is not None:
            changes.append({"all_ads": True, "scale": scale})
    return {"changes": changes} if changes else None


class AdSpendAsk(BaseModel):
    extra_monthly_minor: int = Field(ge=1, le=10**12, description="more ad money a month, in minor units")


def _ad_spend(p: AdSpendAsk, plan: Plan, w: World, text: str | None) -> None:
    if not w.measured("cost_per_lead"):
        raise Cannot(
            "There's no record yet of what an ad lead costs you, so I can't say what that spend would buy.",
            ["cost_per_lead"],
        )
    _need(p.extra_monthly_minor / per_whole(w.currency), text, "an amount of ad money")
    dist = w.ds.drivers["cost_per_lead"].distribution
    assert dist is not None
    plan.extra_leads += p.extra_monthly_minor / float(dist.params["value"]) / WEEKS_PER_MONTH
    plan.extra_cost += p.extra_monthly_minor
    plan.notes.append(
        "Assumed: more ad spend keeps buying leads at today's cost per lead, with no diminishing returns."
    )
    plan.ran.append(f"{_money(p.extra_monthly_minor, w.currency)} more a month on ads")


def _ad_spend_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    amount = ctx["flat"]["marketing_monthly_minor"]
    return {"extra_monthly_minor": amount} if amount else None


class PriceAsk(BaseModel):
    change_pct: float = Field(ge=-90, le=500, description="10 for prices up 10%, -5 for a 5% cut")


def _price(p: PriceAsk, plan: Plan, w: World, text: str | None) -> None:
    sizes = [k for k in ("one_time_deal_size", "retainer_monthly_fee") if w.measured(k)]
    if not sizes:
        raise Cannot(
            "There's no record of won deals yet, so I can't say what a price change would do.", ["one_time_deal_size"]
        )
    _need(p.change_pct, text, "a price change")
    pct = p.change_pct / 100
    for key in sizes:
        plan.factor(key, 1 + pct)
    if w.measured("win_rate"):
        plan.factor("win_rate", max(0.0, 1 + converse.PRICE_ELASTICITY * pct))
        plan.notes.append(
            "Assumed, not measured: every 10% on price changes the deals won by "
            f"{abs(converse.PRICE_ELASTICITY) * 10:.0f}% the other way."
        )
    plan.ran.append(f"prices {'up' if pct > 0 else 'down'} {abs(p.change_pct):g}%")


def _price_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    pct = ctx["flat"]["price_change_pct"]
    return {"change_pct": pct} if pct else None


class HireItem(BaseModel):
    role: str = Field(default="", max_length=60)
    count: int = Field(default=1, ge=1, le=50)
    monthly_cost_minor: int = Field(default=0, ge=0, le=10**12, description="each person's cost a month; 0 if not said")
    start_month: int = Field(default=1, ge=1, le=36, description="months from now; 1 if not said")


class HireAsk(BaseModel):
    people: list[HireItem] = Field(min_length=1, max_length=20)


def _hire(p: HireAsk, plan: Plan, w: World, text: str | None) -> None:
    if any(not h.monthly_cost_minor for h in p.people):
        raise Cannot("What would each person cost a month? I don't guess what someone is paid.", ask_back=True)
    if not w.measured("monthly_costs"):
        raise Cannot(
            "There are no costs in the books yet, so I can't say what a new hire would do to profit or cash.",
            ["monthly_costs"],
        )
    for h in p.people:
        _need(h.monthly_cost_minor / per_whole(w.currency), text, "what a hire costs")
        _need(h.count, text, "a number of hires")
    start = min(h.start_month for h in p.people)
    plan.from_month = start
    plan.extra_cost += sum(h.count * h.monthly_cost_minor for h in p.people)
    sellers = sum(h.count for h in p.people if "sales" in h.role.lower())
    if sellers:
        plan.extra_won += sellers * converse.SALES_HIRE_DEALS_PER_MONTH
        plan.ramp = converse.SALES_HIRE_RAMP_MONTHS
        plan.notes.append(
            f"Assumed, not measured: a salesperson reaches {converse.SALES_HIRE_DEALS_PER_MONTH:g} extra won deal a "
            f"month after {converse.SALES_HIRE_RAMP_MONTHS} months."
        )
    else:
        plan.notes.append("A hire outside sales is taken to add cost only: what they add to sales isn't measured.")
    if len({h.start_month for h in p.people}) > 1:
        plan.notes.append(f"Every hire is taken to start in month {start}, the earliest.")
    for h in p.people:
        role = h.role.lower().strip()
        if "sales" in role:
            who = "1 salesperson" if h.count == 1 else f"{h.count} salespeople"
        else:
            noun = role or "hire"
            who = f"{h.count} {noun}{'' if h.count == 1 or noun.endswith('s') else 's'}"
        each = " each" if h.count != 1 else ""
        when = f", from month {h.start_month}" if h.start_month > 1 else ""
        plan.ran.append(f"{who} at {_money(h.monthly_cost_minor, w.currency)} a month{each}{when}")


_HIRE = re.compile(
    r"\bhir(?:e|ed|es|ing)\s+(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:more\s+|new\s+)?([\w-]+)"
)
_HIRE_COST = re.compile(r"\b(?:at|for|on|costing|paying|paid)\s+" + legacy._AMOUNT)
_IN_MONTH = re.compile(r"\b(?:in|from|starting(?: in)?)\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*")


def _hire_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    low = text.lower()
    m = _HIRE.search(low)
    if m is None:
        return None
    count = _WORDS.get(m.group(1)) or int(m.group(1))
    role = m.group(2).rstrip("s")
    role = "sales" if "sales" in m.group(2) else "" if role in ("people", "person", "employee", "staff") else role
    cost = _HIRE_COST.search(low[m.end() :])
    month = _IN_MONTH.search(low[m.end() :])
    start = legacy._months_until(month.group(1), date.fromisoformat(ctx["today"])) if month else None
    return {
        "people": [
            {
                "role": role,
                "count": min(count, 50),
                "monthly_cost_minor": legacy._minor(cost.group(1), cost.group(2), ctx["currency"]) if cost else 0,
                "start_month": min(start or 1, 36),
            }
        ]
    }


class CostAsk(BaseModel):
    change_monthly_minor: int = Field(
        ge=-(10**12), le=10**12, description="more cost a month is positive, a saving is negative; minor units"
    )


def _cost(p: CostAsk, plan: Plan, w: World, text: str | None) -> None:
    if not w.measured("monthly_costs"):
        raise Cannot(
            "There are no costs in the books yet, so I can't say what a change in costs would do.", ["monthly_costs"]
        )
    _need(p.change_monthly_minor / per_whole(w.currency), text, "a change in costs")
    plan.extra_cost += p.change_monthly_minor
    way = "more" if p.change_monthly_minor > 0 else "less"
    plan.ran.append(f"costs {_money(abs(p.change_monthly_minor), w.currency)} a month {way}")


_COST_UP = re.compile(
    r"\b(?:costs?|rent|expenses?|bills?|salar(?:y|ies)|overheads?)\s+(?:\w+\s+){0,2}?"
    r"(?:go(?:es)?\s+up|ris(?:e|es|ing)|increas(?:e|es|ing))\s+(?:by\s+)?" + legacy._AMOUNT
)


def _cost_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    cut = ctx["flat"]["cost_cut_monthly_minor"]
    if cut:
        return {"change_monthly_minor": -cut}
    m = _COST_UP.search(text.lower())
    if m and "%" not in text[m.end() : m.end() + 2]:
        return {"change_monthly_minor": legacy._minor(m.group(1), m.group(2), ctx["currency"])}
    return None


class CustomerAsk(BaseModel):
    which: Literal["biggest"] = Field(default="biggest", description="only the biggest customer can be asked about")


def _customer_leaves(p: CustomerAsk, plan: Plan, w: World, text: str | None) -> None:
    as_of = w.ds.as_of
    active = [r for r in w.history.retainers if r.started < as_of and (r.ended is None or r.ended >= as_of)]
    if not active:
        raise Cannot(
            "There are no repeating customers (retainers or subscriptions) on record, so I can't tell what one "
            "leaving would take away. One-time deals aren't tied to a customer in the records the simulation reads.",
            ["retainer_monthly_fee"],
        )
    fee = float(max(r.monthly_minor for r in active))
    plan.start_change = lambda s: replace(
        s, retainer_count=max(s.retainer_count - 1, 0), retainer_mrr_minor=max(s.retainer_mrr_minor - fee, 0.0)
    )
    plan.notes.append(
        f"Taken as: your largest repeating customer ({_money(fee, w.currency)} a month) stops paying from now. "
        "One-time work for the same customer isn't counted: the records don't tie one-time deals to a customer."
    )
    plan.ran.append(f"your biggest repeating customer leaves ({_money(fee, w.currency)} a month)")


_CUSTOMER = re.compile(
    r"\b(?:biggest|largest|top|main|best|key)\s+(?:customer|client|account)\b.{0,40}?"
    r"\b(?:leav\w+|left|go(?:es)?|gone|quit\w*|cancel\w*|churn\w*|walk\w*|stop\w*|drop\w*)\b"
    r"|\b(?:los\w+|without)\s+(?:our|my|the)?\s*(?:biggest|largest|top|main|best|key)\s+(?:customer|client|account)\b"
)


def _customer_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    return {"which": "biggest"} if _CUSTOMER.search(text.lower()) else None


class CashAsk(BaseModel):
    survive: bool = Field(default=False, description="true when the question is whether the cash lasts")
    injection_minor: int = Field(default=0, ge=0, le=10**13, description="money put in (a loan, an investment)")


def _cash(p: CashAsk, plan: Plan, w: World, text: str | None) -> None:
    lacking = [k for k in CASH_NEEDS if not w.measured(k)]
    if lacking:
        names = ", ".join(cards._label(k).lower() for k in lacking)
        raise Cannot(f"Cash can't be worked out yet: nothing on record for {names}.", lacking)
    if p.injection_minor:
        _need(p.injection_minor / per_whole(w.currency), text, "an amount of money coming in")
        plan.cash_injection += p.injection_minor
        plan.ran.append(f"{_money(p.injection_minor, w.currency)} put into the business")
    if p.survive or not p.injection_minor:
        plan.goals.append(Goal(kind="cash_floor", target=0, by_month=plan.months or 12, label="Never run out of cash"))
        plan.ran.append("whether the cash lasts")


_SURVIVE = re.compile(
    r"\b(?:surviv\w+|runway|run(?:ning)? out of (?:cash|money)|cash (?:last|hold|run)\w*|stay afloat)\b"
)


def _cash_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    injection = ctx["flat"]["cash_injection_minor"]
    survive = bool(_SURVIVE.search(text.lower()))
    return {"survive": survive, "injection_minor": injection} if (injection or survive) else None


class ChurnAsk(BaseModel):
    change_pct: float = Field(ge=-100, le=900, description="-20 for a fifth fewer repeating customers cancelling")


def _churn(p: ChurnAsk, plan: Plan, w: World, text: str | None) -> None:
    if not w.measured("retainer_churn_monthly"):
        raise Cannot(
            "There's no record of retainers cancelling yet, so I can't say what changing that would do.",
            ["retainer_churn_monthly"],
        )
    _need(p.change_pct, text, "a change in cancellations")
    plan.factor("retainer_churn_monthly", 1 + p.change_pct / 100)
    plan.ran.append(f"{_pct(p.change_pct)} cancellations")


def _churn_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    pct = ctx["flat"]["churn_change_pct"]
    return {"change_pct": pct} if pct else None


class RivalAsk(BaseModel):
    takes_pct: float = Field(gt=0, le=100, description="25 when a quarter of the customers go to the tool or rival")
    work: str = Field(default="", max_length=40, description="leave empty unless a kind of work is named exactly")
    cut_pct: float = Field(
        default=0, ge=0, le=90, description="your own price for that work lowered by this; 0 if not said"
    )


def _rival(p: RivalAsk, plan: Plan, w: World, text: str | None) -> None:
    if not w.measured("win_rate"):
        raise Cannot(
            "There are no won or lost deals on record yet, so I can't say what losing customers would do.",
            ["win_rate"],
        )
    _need(p.takes_pct, text, "how many customers would go")
    _need(p.cut_pct, text, "a price change")
    kind = p.work if works.get(p.work) is not None else next(iter(works.kinds_in(text or "")), "")
    name = works.name_of(kind).lower() if kind else ""
    share = w.mix.get(kind) if kind else 1.0
    if share is None:
        raise Cannot(
            f"I can't tell how much of your money comes from {name}: too few won deals say what was sold.",
            ["Won deals with a title that says what was sold"],
        )
    plan.factor("win_rate", 1 - share * p.takes_pct / 100)
    if p.cut_pct:
        for key in ("one_time_deal_size", "retainer_monthly_fee"):
            if w.measured(key):
                plan.factor(key, 1 - share * p.cut_pct / 100)
    who = f"your {name} customers" if name else "your customers"
    of_all = f", which is {share:.0%} of the money you win" if name else ""
    plan.ran.append(f"a new tool or rival takes {p.takes_pct:g}% of {who}{of_all}")
    if p.cut_pct:
        plan.ran.append(f"your prices for {name or 'your work'} down {p.cut_pct:g}%")
    plan.guess = "How many customers will go to it is your own guess."
    plan.notes.append("Assumed: those customers choose it instead of you from now on, and the rest stay as they are.")
    if any(r.ended is None for r in w.history.retainers):
        plan.notes.append(
            "Customers who already pay you every month are left as they are: losing some would add to it."
        )


_RIVAL_WHO = (
    r"(?:tool|a\.?i\.?|app|software|robot|bot|agent|rival|competitor|chatgpt|platform|product|machine|company|"
    r"someone)s?"
)
_RIVAL_PART = r"(?:(\d{1,2}(?:\.\d)?)\s?%|(\d{1,2}) (?:in|out of) (\d{1,3})|(half|a third|a quarter))"
_RIVAL = re.compile(
    rf"\b{_RIVAL_WHO}\b.{{0,60}}?\b(?:takes?|took|steals?|grabs?|wins?|gets?)\b.{{0,20}}?{_RIVAL_PART}.{{0,40}}?"
    r"\b(?:customers?|clients?|deals?|business|work|sales)\b"
    rf"|\b(?:los\w+)\b.{{0,20}}?{_RIVAL_PART}.{{0,40}}?\b(?:customers?|clients?|deals?|business|work|sales)\b.{{0,30}}?"
    rf"\bto\b.{{0,40}}?\b{_RIVAL_WHO}\b"
)
_PARTS = {"half": 50.0, "a third": 33.0, "a quarter": 25.0}


def _rival_rules(text: str, ctx: dict[str, Any]) -> dict[str, Any] | None:
    m = _RIVAL.search(text.lower())
    if m is None:
        return None
    pct, a, b, word = next(g for g in (m.groups()[:4], m.groups()[4:]) if any(g))
    if word:
        takes = _PARTS[word]
    elif a:
        takes = int(a) / max(int(b), 1) * 100
    else:
        takes = float(pct)
    return {"takes_pct": min(takes, 100.0)} if takes > 0 else None


class DriverAsk(BaseModel):
    driver: Literal[
        "qualify_rate", "win_rate", "retainer_share", "one_time_deal_size", "retainer_monthly_fee",
        "paid_on_time_rate", "days_to_get_paid", "monthly_costs", "leads_per_week", "retainer_churn_monthly",
    ]  # fmt: skip
    change_pct: float = Field(ge=-100, le=900)


def _driver(p: DriverAsk, plan: Plan, w: World, text: str | None) -> None:
    label = LEVERS[p.driver][0]
    if not w.measured(p.driver):
        raise Cannot(f"There's no data yet on {label.lower()}, so I can't change it.", [p.driver])
    _need(p.change_pct, text, f"a change to {label.lower()}")
    plan.factor(p.driver, 1 + p.change_pct / 100)
    plan.ran.append(f"{label.lower()} {'up' if p.change_pct > 0 else 'down'} {abs(p.change_pct):g}%")


for _w in (
    WhatIf(
        "goal", "strategy", "Check a target", "Can we reach 100 new leads in 3 months?",
        "a target to check: its kind, the number, and by which month",
        GoalAsk, _goal, _goal_rules,
    ),
    WhatIf(
        "leads", "gtm", "More or fewer new leads", "What if we get 30% more leads?",
        "more or fewer new leads or contacts coming in, as a percentage",
        LeadsAsk, _leads, _leads_rules,
    ),
    WhatIf(
        "campaign", "gtm", "Stop, halve or double a campaign", "What if we stop the Instagram campaign?",
        "a change to a named campaign or channel, or to the ads in general",
        CampaignAsk, _campaign, _campaign_rules,
    ),
    WhatIf(
        "ad_spend", "gtm", "Put more money into ads", "What if we spend 20,000 more a month on ads?",
        "more ad money a month in general, not on one named campaign",
        AdSpendAsk, _ad_spend, _ad_spend_rules,
    ),
    WhatIf(
        "price", "finance", "A price change", "What if we raise prices 10%?",
        "prices going up or down by a percentage",
        PriceAsk, _price, _price_rules,
    ),
    WhatIf(
        "hire", "people", "Hiring", "What if I hire two people at 40,000 a month each from March?",
        "new hires: how many, the role, what each costs a month (0 if not said), the month they start",
        HireAsk, _hire, _hire_rules,
    ),
    WhatIf(
        "cost", "finance", "A change in costs", "What if rent goes up by 20,000 a month?",
        "costs a month going up or down by an amount",
        CostAsk, _cost, _cost_rules,
    ),
    WhatIf(
        "customer_leaves", "finance", "Your biggest customer leaves", "What if our biggest customer leaves?",
        "the biggest customer or client leaving",
        CustomerAsk, _customer_leaves, _customer_rules,
    ),
    WhatIf(
        "cash", "finance", "Whether the cash lasts", "Will we run out of cash in the next 6 months?",
        "whether the cash lasts, or money put into the business",
        CashAsk, _cash, _cash_rules,
    ),
    WhatIf(
        "churn", "ops", "Fewer customers cancelling", "What if 20% fewer retainers cancel?",
        "repeating customers cancelling more or less often, as a percentage",
        ChurnAsk, _churn, _churn_rules,
    ),
    WhatIf(
        "rival", "strategy", "A new tool or rival takes customers",
        "What if a new AI tool takes 1 in 4 of our customers?",
        "a new tool, an AI product or a competitor taking a share of the customers",
        RivalAsk, _rival, _rival_rules,
    ),
    WhatIf(
        "driver", "strategy", "Nudge one measured number", "What if we win 10% more of our deals?",
        "a percentage change to one measured number that no other part covers",
        DriverAsk, _driver, None,
    ),
):  # fmt: skip
    register(_w)


# ---------------------------------------------------------------- a reading, made into a run


_MONTHS = re.compile(r"(\d+)\s*months?")
_BY_MONTH = re.compile(r"\bby (?:the end of )?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)")


def read_by_rules(text: str, today: date, campaigns: list[str], currency: str = "") -> dict[str, Any]:
    """The plain reader: fixed rules, no model. It reads the common ways of asking and nothing else; whatever it
    doesn't recognise is left out, and a question with nothing recognised comes back as "can't simulate that"."""
    context = {"text": text, "today": today.isoformat(), "campaigns": campaigns, "currency": currency}
    flat = cast(
        dict[str, Any],
        converse._offline_ask(ModelRequest(task="strategy.engine.ask", system="", messages=[], context=context)),
    )
    ctx = {"flat": flat, "today": today.isoformat(), "campaigns": campaigns, "currency": currency}
    said_months = bool(_MONTHS.search(text.lower()) or _BY_MONTH.search(text.lower()))
    out: dict[str, Any] = {"months": flat["months"] if said_months else 0, "about": ""}
    for w in whatifs():
        part = w.rules(text, ctx) if w.rules else None
        if part:
            out[w.key] = part
    return out


def plan_from(reading: BaseModel, world: World, text: str | None) -> Plan:
    """Every filled-in part of the form, applied in turn. Raises `Cannot` with everything that stands in the way."""
    plan = Plan(months=int(getattr(reading, "months", 0) or 0))
    stops: list[Cannot] = []
    for w in whatifs():
        part = getattr(reading, w.key, None)
        if part is None:
            continue
        plan.kinds.append(w.key)
        try:
            w.apply(part, plan, world, text)
        except Cannot as stop:
            stops.append(stop)
    if stops:
        hard = [s for s in stops if not s.ask_back]
        first = (hard or stops)[0]
        missing = list(dict.fromkeys(m for s in stops for m in s.missing))
        raise Cannot(first.reply, missing, ask_back=not hard)
    return plan


MOVES_CONTACTS = {"leads", "campaign", "ad_spend"}  # the what-ifs that change how many new contacts come in


def spec_from(plan: Plan, world: World) -> Spec:
    """The plan as the engine's settings. A question that names no target is checked against the active goal when
    the change can move it: any change for a goal in money or deals, a change in new contacts for a goal counted in
    subscribers or leads."""
    goals = list(plan.goals)
    if not goals and world.goal is not None and (world.goal.kind not in FUNNEL or set(plan.kinds) <= MOVES_CONTACTS):
        goals = [world.goal]  # a change that names no target is checked against the goal it can move
    months = plan.months or max([g.by_month for g in goals], default=12)
    if plan.from_month > 1 and len(plan.kinds) > 1:
        plan.notes.append(f"Every change is taken to start in month {plan.from_month}, when the hire starts.")
    try:
        spec = Spec(
            months=months,
            levers=Levers(
                factors={k: min(v, 10.0) for k, v in plan.factors.items()},
                from_month=min(plan.from_month, months),
                extra_monthly_cost_minor=plan.extra_cost,
                extra_leads_per_week=plan.extra_leads,
                extra_won_deals_per_month=plan.extra_won,
                ramp_months=plan.ramp,
                cash_injection_minor=plan.cash_injection,
            ),
            goals=[g.model_copy(update={"by_month": min(g.by_month, months)}) for g in goals][:10],
            assumptions=plan.notes[:12],
        )
    except ValidationError as exc:
        raise Cannot(f"Those settings are out of range: {exc.errors()[0]['msg']}", ask_back=True) from exc
    if plan.campaign_changes:
        with_campaigns, reply = camp.apply_changes(spec, plan.campaign_changes, world.sources, world.ds)
        if with_campaigns is None:
            raise Cannot(reply, ["leads_per_week"] if "no new contacts" in reply else [])
        spec = with_campaigns
    return spec


def what_i_ran(plan: Plan, spec: Spec) -> str:
    """One line, written by code from the settings, so a misreading is plain to see."""
    parts = "; ".join(plan.ran) or "carrying on as now"
    return f"What I ran: {parts}, over {spec.months} month{'s' * (spec.months != 1)}."[:1000]


CAN_ASK = "I can try a target, more or fewer leads, a campaign stopped or grown, a price change, hiring, a change "
CAN_ASK += "in costs, your biggest customer leaving, a new tool or rival taking customers, and whether the cash lasts."
