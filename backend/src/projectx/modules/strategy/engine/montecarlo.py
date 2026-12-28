"""Simulation engine, step 2: run the driver tree forward, thousands of times, and say what came out.

The tree (each month, in each of the futures):
    leads        ~ a count around the weekly rate (the rate itself is uncertain, drawn once per future)
    deals        = leads that become a deal         (rate drawn once per future)
    won          = deals that are won               (rate drawn once per future)
    retainers    = won deals that are retainers; the rest are one-time
    one-time rev = the sum of that many deal sizes drawn from the measured deal-size distribution
    recurring    = retainers still paying: last month's, minus those that cancel, billed from the month after the win
    revenue      = one-time + recurring
    cash in      = revenue, paid on time (or one month later) after the measured days to get paid
    profit       = revenue - costs;  cash = cash today + cash in - costs
    subscribers  = leads that reach the subscriber stage, and the same for the lead stage (the measured shares):
                   what a marketing goal counts (GTM's new_subscribers and new_leads)

A question about new subscribers or new leads only needs the first of these: it runs before there are any sales on
record, and says that revenue can't be worked out yet.

Rules (from the brief):
- Numbers come from the drivers and from code, never from a model. A driver with no data is not guessed: the run says
  what is missing, and any goal that needs it is reported as unavailable instead of given a made-up probability.
- At least 10,000 futures. A fixed seed (derived from the question unless one is given), so the same question gives the
  same answer. Every random quantity has its own stream, so changing one lever moves only what it should: that is what
  lets step 3 tell a real effect from noise.
- Ranges, not points: p10 / p50 / p90 per month, and a probability for each goal with its own margin of error.
- It never acts. It returns numbers; proposals still go through the policy engine.

What is already on its way (deals still open, work sold and not billed, bills and tax to pay, people joining or
leaving) comes from `ahead.py` and is added to the futures: a win from a new contact lands after the days your wins
take, and the deals open today fill the months before that.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, Field, model_validator

from projectx.modules.strategy.engine.ahead import NOTHING, Ahead, Pipeline, look
from projectx.modules.strategy.engine.drivers import Distribution, Driver, DriverSet
from projectx.modules.strategy.engine.history import History

WEEKS_PER_MONTH = 52 / 12
MIN_RUNS = 10_000
DEFAULT_RUNS = 10_000
MAX_RUNS = 100_000
MAX_MONTHS = 36
BLOCK = 2_500  # futures drawn at a time, to keep memory small; the answer does not depend on it

# The drivers a question may change, and which way is better (for the sensitivity step).
LEVERS: dict[str, tuple[str, bool]] = {
    "leads_per_week": ("New leads a week", True),
    "qualify_rate": ("Leads that become a deal", True),
    "win_rate": ("Deals won", True),
    "retainer_share": ("Won deals that are retainers", True),
    "one_time_deal_size": ("One-time deal size", True),
    "retainer_monthly_fee": ("Monthly retainer fee", True),
    "retainer_churn_monthly": ("Retainers that cancel in a month", False),
    "paid_on_time_rate": ("Invoices paid on time", True),
    "days_to_get_paid": ("Days to get paid", False),
    "monthly_costs": ("Costs a month", False),
}
GoalKind = Literal[
    "revenue_total", "monthly_revenue", "mrr", "cash_floor", "profit_total", "deals_won", "new_subscribers", "new_leads"
]
FUNNEL: dict[str, tuple[str, str]] = {  # goal kind -> (the driver: share of new contacts reaching it, the stage)
    "new_subscribers": ("reach_subscriber", "subscriber"),
    "new_leads": ("reach_lead", "lead"),
}
COUNT_KINDS = ("deals_won", "new_subscribers", "new_leads")
SERIES_OF: dict[str, str] = {  # goal kind -> the series it is read from
    "revenue_total": "revenue",
    "monthly_revenue": "revenue",
    "mrr": "recurring",
    "deals_won": "won",
    "profit_total": "profit",
    "cash_floor": "cash",
    "new_subscribers": "new_subscribers",
    "new_leads": "new_leads",
}
CASH_NEEDS = ("monthly_costs", "paid_on_time_rate", "days_to_get_paid", "cash_on_hand")


# ---------------------------------------------------------------- the question


class Goal(BaseModel):
    kind: GoalKind
    target: float = Field(
        description="Money kinds in minor units; deals_won, new_subscribers and new_leads are counts; cash_floor is "
        "the least cash"
    )
    by_month: int = Field(ge=1, le=MAX_MONTHS, description="months from now, 1 = the coming month")
    label: str = Field(default="", max_length=120)


class Levers(BaseModel):
    """What the question changes. Everything not named stays as measured."""

    factors: dict[str, float] = Field(default_factory=dict, description="driver key -> multiplier, e.g. win_rate: 1.1")
    from_month: int = Field(default=1, ge=1, le=MAX_MONTHS, description="the month the changes start (1 = now)")
    extra_monthly_cost_minor: int = Field(default=0, ge=-(10**12), le=10**12)
    extra_leads_per_week: float = Field(default=0.0, ge=0, le=10_000)
    extra_won_deals_per_month: float = Field(default=0.0, ge=0, le=1_000, description="e.g. a new salesperson")
    ramp_months: int = Field(default=0, ge=0, le=12, description="months for extra_won_deals_per_month to reach full")
    cash_injection_minor: int = Field(default=0, ge=0, le=10**13)

    @model_validator(mode="after")
    def _known(self) -> Levers:
        for k, v in self.factors.items():
            if k not in LEVERS:
                raise ValueError(f"'{k}' is not a driver a question can change")
            if not (0.0 <= v <= 10.0):
                raise ValueError(f"The change to '{k}' must be between 0x and 10x")
        return self


class Spec(BaseModel):
    months: int = Field(default=12, ge=1, le=MAX_MONTHS)
    runs: int = Field(default=DEFAULT_RUNS, ge=MIN_RUNS, le=MAX_RUNS)
    seed: int | None = None
    levers: Levers = Field(default_factory=Levers)
    goals: list[Goal] = Field(default_factory=list, max_length=10)
    # Optional shape over time (step 8): one multiplier per month on new leads, and a steady monthly drift.
    season: list[float] | None = Field(default=None, max_length=MAX_MONTHS)
    trend_per_month: float = Field(default=0.0, ge=-0.2, le=0.2)
    assumptions: list[str] = Field(
        default_factory=list, max_length=12, description="plain words, carried onto the card"
    )

    def effective_seed(self) -> int:
        if self.seed is not None:
            return self.seed
        blob = json.dumps(self.model_dump(exclude={"seed", "runs"}), sort_keys=True, default=str)
        return int.from_bytes(hashlib.sha256(blob.encode()).digest()[:8], "big")


@dataclass(frozen=True)
class Start:
    """Where the business stands on the day the futures begin."""

    cash_minor: float | None
    retainer_count: int
    retainer_mrr_minor: float
    receivable_minor: float
    receivable_in_months: float  # how far away the typical unpaid invoice's due date is (0 = already due)
    ahead: Ahead = NOTHING  # what is already settled or in progress


def start_state(history: History, ds: DriverSet) -> Start:
    as_of = ds.as_of
    active = [r for r in history.retainers if r.started < as_of and (r.ended is None or r.ended >= as_of)]
    unpaid = [i for i in history.invoices if i.issued < as_of and (i.paid_on is None or i.paid_on >= as_of)]
    owed = float(sum(i.total_minor for i in unpaid))
    if owed and any(i.due for i in unpaid):
        offsets = [max(((i.due or as_of) - as_of).days, 0) / 30 for i in unpaid]
        months = float(np.average(offsets, weights=[i.total_minor for i in unpaid]))
    else:
        months = 0.0
    cash = ds.drivers.get("cash_on_hand")
    cash_minor = None
    if cash is not None and cash.distribution is not None:
        cash_minor = float(cash.distribution.params["value"])
    return Start(
        cash_minor,
        len(active),
        float(sum(r.monthly_minor for r in active)),
        owed,
        months,
        look(history, as_of, ds.half_life_weeks),
    )


# ---------------------------------------------------------------- what came out


@dataclass
class Outcome:
    status: Literal["ok", "needs_data"]
    spec: Spec
    seed: int
    missing: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # plain-words assumptions this run made
    series: dict[str, np.ndarray] = field(default_factory=dict)  # name -> (runs, months)
    unavailable: dict[str, str] = field(default_factory=dict)  # series name -> why

    def has(self, name: str) -> bool:
        return name in self.series

    def band(self, name: str) -> list[dict[str, float]]:
        a = self.series[name]
        p10, p50, p90 = np.percentile(a, [10, 50, 90], axis=0)
        mean = a.mean(axis=0)
        return [
            {"month": i + 1, "p10": float(p10[i]), "p50": float(p50[i]), "p90": float(p90[i]), "mean": float(mean[i])}
            for i in range(a.shape[1])
        ]

    def total(self, name: str, by_month: int | None = None) -> np.ndarray:
        a = self.series[name]
        return a[:, : by_month or a.shape[1]].sum(axis=1)

    def total_range(self, name: str, by_month: int | None = None) -> dict[str, float]:
        t = self.total(name, by_month)
        p10, p50, p90 = np.percentile(t, [10, 50, 90])
        return {"p10": float(p10), "p50": float(p50), "p90": float(p90), "mean": float(t.mean())}

    def goal_hits(self, g: Goal) -> np.ndarray | None:
        """For each future: did it hit the goal? None when the data needed is missing."""
        metric = self.goal_metric(g)
        return None if metric is None else metric >= g.target

    def goal_metric(self, g: Goal) -> np.ndarray | None:
        """The number each future ended with, for the thing the goal measures (None when it can't be worked out)."""
        by = min(g.by_month, self.spec.months)
        s = self.series
        name = SERIES_OF[g.kind]
        if name not in s:
            return None
        if g.kind in ("monthly_revenue", "mrr"):
            return s[name][:, by - 1]
        if g.kind == "cash_floor":
            return s[name][:, :by].min(axis=1)
        return s[name][:, :by].sum(axis=1)

    def _need(self, g: Goal) -> str:
        """The series a goal is about, as `unavailable` names it."""
        if g.kind in FUNNEL:
            return g.kind
        return {"profit_total": "profit", "cash_floor": "cash"}.get(g.kind, "revenue")

    def goal_result(self, g: Goal) -> dict[str, Any]:
        out: dict[str, Any] = {**g.model_dump(), "by_month": min(g.by_month, self.spec.months)}
        hits = self.goal_hits(g)
        if hits is None:
            out.update(probability=None, reason=self.unavailable.get(self._need(g), "the data it needs is missing"))
            return out
        p = float(hits.mean())
        se = math.sqrt(max(p * (1 - p), 1e-12) / len(hits))
        out.update(probability=p, low=max(0.0, p - 1.96 * se), high=min(1.0, p + 1.96 * se), reason=None)
        return out

    def view(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "status": self.status,
            "runs": self.spec.runs,
            "seed": self.seed,
            "months": self.spec.months,
            "missing": self.missing,
            "assumptions": self.notes,
            "unavailable": self.unavailable,
        }
        if self.status != "ok":
            return out
        out["monthly"] = {
            k: self.band(k) for k in ("revenue", "recurring", "cash", "profit", "leads", *FUNNEL) if self.has(k)
        }
        totals = {"revenue": "revenue", "deals_won": "won", "profit": "profit", "leads": "leads"}
        out["totals"] = {
            name: self.total_range(key) for name, key in {**totals, **{k: k for k in FUNNEL}}.items() if self.has(key)
        }
        if self.has("cash"):
            out["lowest_cash"] = _range(self.series["cash"].min(axis=1))
        out["goals"] = [self.goal_result(g) for g in self.spec.goals]
        return out


def _range(a: np.ndarray) -> dict[str, float]:
    p10, p50, p90 = np.percentile(a, [10, 50, 90])
    return {"p10": float(p10), "p50": float(p50), "p90": float(p90), "mean": float(a.mean())}


# ---------------------------------------------------------------- the engine


def _present(ds: DriverSet, key: str) -> Driver | None:
    d = ds.drivers.get(key)
    return d if d is not None and d.distribution is not None else None


def check(ds: DriverSet, start: Start) -> tuple[list[str], dict[str, str], list[str], bool, bool]:
    """What the revenue tree is missing, why cash/profit might be unavailable, the plain assumptions, and which
    of cash and profit can be shown."""
    missing = [k for k in ("leads_per_week", "qualify_rate", "win_rate", "one_time_deal_size") if not _present(ds, k)]
    notes: list[str] = []
    share, fee = _present(ds, "retainer_share"), _present(ds, "retainer_monthly_fee")
    if share and not fee:
        never = share.distribution is not None and share.distribution.params.get("a", 1.0) - 0.5 < 1e-9
        if never:  # not one retainer won in the window: there is no fee to measure, and that is an answer
            notes.append("No retainer has been won, so new deals are treated as one-time.")
        else:
            missing.append("retainer_monthly_fee")
    if start.retainer_count and not _present(ds, "retainer_churn_monthly"):
        missing.append("retainer_churn_monthly")
    if not share:
        notes.append("No retainer wins on record, so new deals are treated as one-time.")
    unavailable: dict[str, str] = {}
    profit_ok = _present(ds, "monthly_costs") is not None
    if not profit_ok:
        unavailable["profit"] = "There are no costs in the books yet, so profit can't be worked out."
    lacking = [k for k in CASH_NEEDS if not _present(ds, k)]
    cash_ok = not lacking
    if not cash_ok:
        names = ", ".join(LEVERS.get(k, (k.replace("_", " "),))[0].lower() for k in lacking)
        unavailable["cash"] = f"Cash can't be worked out yet: nothing on record for {names}."
    return missing, unavailable, notes, cash_ok, profit_ok


def _month_factor(spec: Spec, key: str) -> np.ndarray:
    f = spec.levers.factors.get(key, 1.0)
    out = np.ones(spec.months)
    out[spec.levers.from_month - 1 :] = f
    return out


def _weekly_rate(dist: Distribution, rng: np.random.Generator, n: int) -> tuple[np.ndarray, float | None]:
    if dist.kind == "gamma_poisson":
        p = dist.params
        return rng.gamma(p["shape"], 1.0 / p["rate"], n), p.get("dispersion")
    return np.maximum(dist.sample(rng, n), 0.0), None


def _sum_by_cell(draws: np.ndarray, counts: np.ndarray, factor: np.ndarray, months: int) -> np.ndarray:
    """Add up `counts[r, m]` draws per (run, month) cell; `factor[m]` scales every draw in month m."""
    runs = counts.shape[0]
    cells = np.repeat(np.arange(runs * months), counts.ravel())
    month_of = cells % months
    return np.bincount(cells, weights=draws * factor[month_of], minlength=runs * months).reshape(runs, months)


def simulate(ds: DriverSet, start: Start, spec: Spec) -> Outcome:
    seed = spec.effective_seed()
    missing, unavailable, notes, cash_ok, profit_ok = check(ds, start)
    notes = [*spec.assumptions, *notes]
    money = True
    asks_funnel_only = bool(spec.goals) and all(g.kind in FUNNEL for g in spec.goals)
    if missing and asks_funnel_only and _present(ds, "leads_per_week"):
        # Only new subscribers or leads are asked about: they don't need the sales records.
        names = ", ".join(LEVERS.get(k, (k.replace("_", " "),))[0].lower() for k in missing)
        unavailable["revenue"] = f"Revenue can't be worked out yet: nothing on record for {names}."
        missing = [FUNNEL[g.kind][0] for g in spec.goals if not _present(ds, FUNNEL[g.kind][0])]
        missing = list(dict.fromkeys(missing))
        money = cash_ok = profit_ok = False
    if missing:
        return Outcome("needs_data", spec, seed, missing, notes, {}, unavailable)
    if money:
        notes.extend(start.ahead.notes(spec.months, ds.currency))
    for g in spec.goals:
        if g.kind in FUNNEL and not _present(ds, FUNNEL[g.kind][0]):
            stage = FUNNEL[g.kind][1]
            unavailable[g.kind] = f"There aren't enough new contacts on record yet to tell how many become {stage}s."
    if any(g.kind in FUNNEL for g in spec.goals):
        notes.append(
            "New subscribers and leads are counted among new contacts; existing contacts who move up later aren't "
            "counted, so those figures lean low."
        )
    for g in spec.goals:
        if g.by_month > spec.months:
            notes.append(f"'{g.label or g.kind}' is checked at month {spec.months}, the end of the run.")
    streams = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(13)]
    parts: list[dict[str, np.ndarray]] = []
    left = spec.runs
    while left > 0:
        n = min(BLOCK, left)
        parts.append(_block(ds, start, spec, streams, n, cash_ok, profit_ok, money))
        left -= n
    series = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    return Outcome("ok", spec, seed, [], notes, series, unavailable)


def _by_month(rows: tuple[tuple[int, int], ...], months: int) -> np.ndarray:
    out = np.zeros(months)
    for m, v in rows:
        if m < months:
            out[m] += v
    return out


def _waiting(p: Pipeline, q: np.ndarray, months: int, n: int) -> np.ndarray:
    """How many recent contacts without a deal are expected to still become one, by the month the answer falls."""
    out = np.zeros((n, months))
    for w in p.waiting:
        still = q[:, 0] * w.held
        chance = still / np.maximum(still + 1 - q[:, 0], 1e-9)
        for m, share in enumerate(w.lands[:months]):
            out[:, m] += w.count * chance * share
    return out


def _open_deals(
    p: Pipeline, d: dict[str, Distribution], w: np.ndarray, months: int, n: int, rng: np.random.Generator, has_ret: bool
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The deals open today, each won or not in each future and in the month one of its age usually is: wins, one-time
    money, new retainers and their monthly fees."""
    won, once = np.zeros((n, months), dtype=np.int64), np.zeros((n, months))
    ret, fee = np.zeros((n, months), dtype=np.int64), np.zeros((n, months))
    runs = np.arange(n)
    for deal in p.open_deals:
        lands = rng.choice(np.array(deal.waits), size=n)
        inside = lands < months
        month = np.minimum(lands, months - 1)
        rate = w[runs, month]
        yes = rate * deal.held_if_won
        chance = yes / np.maximum(yes + (1 - rate) * deal.held_if_lost, 1e-9)
        hit = inside & (rng.random(n) < chance)
        won[runs[hit], month[hit]] += 1
        kind = "retainer_monthly_fee" if deal.retainer else "one_time_deal_size"
        if deal.value_minor > 0:
            worth: np.ndarray | float = float(deal.value_minor)  # its own price: already said to the customer
        else:
            worth = d[kind].sample(rng, n)[hit] if kind in d else 0.0
        if deal.retainer and has_ret:
            ret[runs[hit], month[hit]] += 1
            fee[runs[hit], month[hit]] += worth
        elif not deal.retainer:
            once[runs[hit], month[hit]] += worth
    return won, once, ret, fee


def _block(
    ds: DriverSet,
    start: Start,
    spec: Spec,
    gen: list[np.random.Generator],
    n: int,
    cash_ok: bool,
    profit_ok: bool,
    money: bool = True,
) -> dict[str, np.ndarray]:
    M, lv = spec.months, spec.levers
    g_rate, g_leads, g_deals, g_won, g_split, g_size, g_fee, g_churn, g_cost, g_lag, g_misc, g_reach, g_ahead = gen
    ahead = start.ahead
    d = {k: dr.distribution for k, dr in ds.drivers.items() if dr.distribution is not None}

    def beta_run(key: str, g: np.random.Generator) -> np.ndarray:
        dist = d.get(key)
        return dist.sample(g, n) if dist is not None else np.zeros(n)

    def rate(key: str, g: np.random.Generator) -> np.ndarray:  # (n, M), kept inside 0..1
        out: np.ndarray = np.clip(beta_run(key, g)[:, None] * _month_factor(spec, key)[None, :], 0.0, 1.0)
        return out

    # ---- leads
    lam_week, disp = _weekly_rate(d["leads_per_week"], g_rate, n)
    shape = _month_factor(spec, "leads_per_week")
    if spec.season is not None:
        s = np.ones(M)
        s[: len(spec.season)] = spec.season[:M]
        shape = shape * s
    if spec.trend_per_month:
        shape = shape * (1 + spec.trend_per_month) ** np.arange(1, M + 1)
    extra = np.zeros(M)
    extra[lv.from_month - 1 :] = lv.extra_leads_per_week
    month_mean = np.maximum(lam_week[:, None] * shape[None, :] + extra[None, :], 0.0) * WEEKS_PER_MONTH
    if disp:
        k = disp * WEEKS_PER_MONTH
        month_mean = g_leads.gamma(k, np.maximum(month_mean, 1e-12) / k)
    leads = g_leads.poisson(month_mean)

    # ---- how many of them reach the funnel stages a marketing goal counts (a stream of its own: nothing else moves)
    funnel: dict[str, np.ndarray] = {"leads": leads.astype(float)}
    for kind, (key, _stage) in FUNNEL.items():
        if key in d:
            share = np.clip(d[key].sample(g_reach, n), 0.0, 1.0)[:, None]
            funnel[kind] = g_reach.binomial(leads, np.broadcast_to(share, leads.shape)).astype(float)
    if not money:
        return funnel

    # ---- deals, won, split
    q, w = rate("qualify_rate", g_rate), rate("win_rate", g_rate)
    if ahead.pipeline is None:
        deals = g_deals.binomial(leads, q)
        won = g_won.binomial(deals, w)
    else:  # a win lands some time after the contact arrives: count the contacts whose answer falls in each month
        due = np.zeros_like(month_mean)
        for k, part in enumerate(ahead.pipeline.lag[:M]):
            due[:, k:] += part * month_mean[:, : M - k]
        waiting = _waiting(ahead.pipeline, q, M, n)
        deals = g_deals.binomial(g_ahead.poisson(due), q) + g_ahead.poisson(waiting)
        won = g_won.binomial(deals, w)
    if lv.extra_won_deals_per_month:
        ramp = np.ones(M)
        for m in range(M):
            since = m - (lv.from_month - 1)
            ramp[m] = 0.0 if since < 0 else (1.0 if lv.ramp_months == 0 else min(1.0, (since + 1) / lv.ramp_months))
        won = won + g_misc.poisson(lv.extra_won_deals_per_month * ramp[None, :].repeat(n, axis=0))
    has_ret = _present(ds, "retainer_share") is not None and _present(ds, "retainer_monthly_fee") is not None
    share = rate("retainer_share", g_rate) if has_ret else np.zeros((n, M))
    new_ret = g_split.binomial(won, share)
    one_time = won - new_ret

    # ---- money in
    size = d["one_time_deal_size"]
    ot_rev = _sum_by_cell(
        size.sample(g_size, int(one_time.sum())), one_time, _month_factor(spec, "one_time_deal_size"), M
    )
    new_fee = np.zeros((n, M))
    if has_ret:
        new_fee = _sum_by_cell(
            d["retainer_monthly_fee"].sample(g_fee, int(new_ret.sum())),
            new_ret,
            _month_factor(spec, "retainer_monthly_fee"),
            M,
        )
    churn = (
        np.clip(
            beta_run("retainer_churn_monthly", g_churn)[:, None]
            * _month_factor(spec, "retainer_churn_monthly")[None, :],
            0,
            1,
        )
        if "retainer_churn_monthly" in d
        else np.zeros((n, M))
    )
    if ahead.pipeline is not None and ahead.pipeline.open_deals:
        more_won, more_once, more_ret, more_fee = _open_deals(ahead.pipeline, d, w, M, n, g_ahead, has_ret)
        won, ot_rev = won + more_won, ot_rev + more_once
        new_ret, new_fee = new_ret + more_ret, new_fee + more_fee
    if ahead.by_milestone:  # work billed in parts: the money of a new deal comes in over the months of its project
        parts = np.zeros_like(ot_rev)
        for k, part in enumerate(ahead.milestone_lag[:M]):
            parts[:, k:] += part * ot_rev[:, : M - k]
        ot_rev = (1 - ahead.by_milestone) * ot_rev + ahead.by_milestone * parts
    ot_rev = ot_rev + _by_month(ahead.sold, M)[None, :]
    count = np.full(n, start.retainer_count, dtype=np.int64)
    mrr = np.full(n, start.retainer_mrr_minor, dtype=float)
    recurring = np.zeros((n, M))
    for m in range(M):
        gone = g_churn.binomial(count, churn[:, m])
        mrr = mrr - mrr * gone / np.maximum(count, 1)
        count = count - gone
        recurring[:, m] = mrr
        mrr = mrr + new_fee[:, m]  # a retainer won this month bills from the next
        count = count + new_ret[:, m]
    revenue = ot_rev + recurring
    out: dict[str, np.ndarray] = {"revenue": revenue, "recurring": recurring, "won": won.astype(float), **funnel}

    # ---- costs, profit, cash
    if profit_ok:
        c = d["monthly_costs"].params
        extra_cost = np.zeros(M)
        extra_cost[lv.from_month - 1 :] = lv.extra_monthly_cost_minor
        extra_cost += np.cumsum(_by_month(ahead.pay, M))
        cf = _month_factor(spec, "monthly_costs")
        if ahead.prices_per_year is not None and M >= 6:
            cf = cf * (1 + ahead.prices_per_year) ** (np.arange(1, M + 1) / 12)
        costs = np.maximum(
            g_cost.normal(np.maximum(c["mean"] * cf + extra_cost, 0.0), max(c["sd"], 0.0) * cf, (n, M)),
            c.get("floor", 0.0),
        )
        out["profit"] = revenue - costs
        if cash_ok:
            p_on = np.clip(beta_run("paid_on_time_rate", g_lag) * _month_factor(spec, "paid_on_time_rate").mean(), 0, 1)
            days = np.maximum(
                d["days_to_get_paid"].sample(g_lag, n) * _month_factor(spec, "days_to_get_paid").mean(), 0
            )
            lag = days / 30.0
            a = np.floor(lag).astype(int)
            frac = lag - a
            cash_in = np.zeros((n, M))
            for k in range(M + 1):
                w_on = np.where(a == k, 1 - frac, 0.0) + np.where(a + 1 == k, frac, 0.0)
                w_late = np.where(a + 1 == k, 1 - frac, 0.0) + np.where(a + 2 == k, frac, 0.0)
                wk = p_on * w_on + (1 - p_on) * w_late
                if k < M:
                    cash_in[:, k:] += revenue[:, : M - k] * wk[:, None]
            if start.receivable_minor:  # invoices already out: the same promise, from the day they fall due
                k0 = int(start.receivable_in_months)
                if k0 < M:
                    cash_in[:, k0] += start.receivable_minor * p_on
                if k0 + 1 < M:
                    cash_in[:, k0 + 1] += start.receivable_minor * (1 - p_on)
            cash_in = cash_in - _by_month(ahead.owed, M)[None, :]
            cash_start = float(start.cash_minor or 0.0) + lv.cash_injection_minor
            out["cash"] = cash_start + np.cumsum(cash_in - costs, axis=1)
    return out
