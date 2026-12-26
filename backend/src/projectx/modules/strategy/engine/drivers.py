"""Every driver of the business, measured from its own history, as a distribution with a quality score.

The driver tree (built on this in the simulator):
    new one-time revenue = leads x qualify rate x (1 - retainer share) x win rate x one-time deal size
    new retainer revenue = leads x qualify rate x retainer share x win rate x monthly fee
    retained revenue     = last month's retainers x (1 - churn)
    cash in              = invoices x share paid on time, delayed by days to get paid
    profit               = revenue - costs

How each kind of driver is fitted (plain statistics, no model):
- Rates (win rate, churn…): a Beta distribution from successes and trials, starting from Beta(1/2, 1/2), which
  assumes nothing about the rate. A few data points give a wide spread; many give a narrow one.
- Counts per week (leads, meetings): the rate is uncertain (a Gamma distribution over it), and weeks vary more
  than chance alone when the history shows they do (negative binomial). Both come from the weekly counts.
- Amounts and durations (deal size, days to get paid): lognormal from a robust centre and spread (one huge deal
  can't drag the typical deal), or, with 12 or more data points, the data itself resampled.
- Monthly costs: the average month and how much months differ.
Recent weeks count more: a data point's weight halves every `half_life_weeks` (8 by default). The change
detector can shorten it when conditions shift.

Missing is said, not guessed: a driver with no data has no distribution and status "missing", and anything that
needs it must say so rather than invent a number.
"""

from __future__ import annotations

import itertools
import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Literal

import numpy as np

from projectx.kernel.money import format_money
from projectx.modules.strategy.engine.history import FUNNEL_STAGES, RETAINER_KINDS, History

Kind = Literal["beta", "gamma_poisson", "lognormal", "empirical", "normal", "fixed"]
Status = Literal["measured", "thin", "missing"]

HALF_LIFE_WEEKS = 8.0
WINDOW_WEEKS = 52
MATURE_DAYS = 28  # a lead younger than this hasn't had a fair chance to turn into a deal yet
REACH_MATURE_DAYS = 7  # a new contact younger than this hasn't had a fair chance to subscribe or become a lead yet
REACH = {  # the share of new contacts that reach a funnel stage: what turns new contacts into a marketing goal's count
    "subscriber": ("reach_subscriber", "New contacts who become subscribers"),
    "lead": ("reach_lead", "New contacts who become leads"),
}
EMPIRICAL_FROM = 12  # with this many data points, resample the data instead of fitting a curve
PRIOR = (0.5, 0.5)  # Beta(1/2, 1/2): no opinion about a rate before seeing data
SUMMARY_DRAWS = 20_000


# ---------------------------------------------------------------- distributions


@dataclass(frozen=True)
class Distribution:
    kind: Kind
    params: dict[str, float] = field(default_factory=dict)
    values: tuple[float, ...] = ()  # empirical only
    weights: tuple[float, ...] = ()

    def sample(self, rng: np.random.Generator, size: int) -> np.ndarray:
        p = self.params
        if self.kind == "beta":
            return rng.beta(p["a"], p["b"], size)
        if self.kind == "gamma_poisson":
            # The weekly rate itself is uncertain: draw it once per future, then the weeks around it.
            rate = rng.gamma(p["shape"], 1.0 / p["rate"], size)
            if p.get("dispersion"):
                r = p["dispersion"]
                rate = rng.gamma(r, np.maximum(rate, 1e-12) / r)
            return rng.poisson(rate).astype(float)
        if self.kind == "lognormal":
            return np.maximum(rng.lognormal(p["mu"], p["sigma"], size) - p.get("shift", 0.0), 0.0)
        if self.kind == "empirical":
            w = np.asarray(self.weights)
            return rng.choice(np.asarray(self.values), size=size, p=w / w.sum())
        if self.kind == "normal":
            return np.maximum(rng.normal(p["mean"], p["sd"], size), p.get("floor", -math.inf))
        return np.full(size, p["value"])

    def summary(self) -> dict[str, float]:
        draws = self.sample(np.random.default_rng(0), SUMMARY_DRAWS)
        p10, p50, p90 = np.percentile(draws, [10, 50, 90])
        return {"mean": float(draws.mean()), "p10": float(p10), "p50": float(p50), "p90": float(p90)}


# ---------------------------------------------------------------- quality


@dataclass(frozen=True)
class Quality:
    observations: int  # data points used
    effective: float  # after recent ones are given more weight
    weeks_of_history: float
    weeks_since_last: float | None
    longest_gap_weeks: float  # the longest silence between two data points
    score: float  # 0 (nothing) to 1 (plenty, recent, steady)
    status: Status


def quality(
    dates: Sequence[date], as_of: date, *, effective: float, enough: float, start: date | None = None
) -> Quality:
    """Score = half volume (enough data?), a quarter span (half a year of it?), a quarter recency (anything in
    the last 4 weeks?), reduced by long silences inside the history."""
    ordered = sorted(dates)
    if not ordered:
        return Quality(0, 0.0, 0.0, None, 0.0, 0.0, "missing")
    first = min(ordered[0], start) if start else ordered[0]
    span_weeks = max((as_of - first).days / 7, 0.0)
    since = (as_of - ordered[-1]).days / 7
    gaps = [(b - a).days / 7 for a, b in itertools.pairwise(ordered)]
    longest = max(gaps, default=0.0)
    volume = min(1.0, effective / enough)
    span = min(1.0, span_weeks / 26)
    recency = 1.0 if since <= 4 else 0.5 ** ((since - 4) / 8)
    score = (0.5 * volume + 0.25 * span + 0.25 * recency) * (1 - min(0.5, longest / max(span_weeks, 1.0)))
    status: Status = "measured" if score >= 0.5 else "thin"
    return Quality(
        len(ordered),
        round(effective, 2),
        round(span_weeks, 1),
        round(since, 1),
        round(longest, 1),
        round(score, 3),
        status,
    )


# ---------------------------------------------------------------- drivers


@dataclass(frozen=True)
class Driver:
    key: str
    label: str
    unit: str  # share | count_per_week | minor | days | hours | minor_per_month | minor_per_lead
    distribution: Distribution | None  # None when missing
    quality: Quality
    note: str  # plain words: what it's based on
    in_tree: bool = True  # part of the revenue tree, or supporting detail
    breakdown: dict[str, float] = field(default_factory=dict)

    @property
    def missing(self) -> bool:
        return self.distribution is None

    def view(self, currency: str) -> dict[str, Any]:
        out: dict[str, Any] = {
            "key": self.key,
            "label": self.label,
            "unit": self.unit,
            "currency": currency if "minor" in self.unit else None,
            "status": self.quality.status,
            "in_tree": self.in_tree,
            "note": self.note,
            "quality": self.quality.__dict__,
            "breakdown": self.breakdown,
            "distribution": None,
            "summary": None,
        }
        if self.distribution is not None:
            d = self.distribution
            out["distribution"] = {"kind": d.kind, "params": {k: round(v, 6) for k, v in d.params.items()}}
            out["summary"] = {k: round(v, 4) for k, v in d.summary().items()}
        return out


@dataclass
class DriverSet:
    as_of: date
    currency: str
    half_life_weeks: float
    drivers: dict[str, Driver]
    score: float  # overall data quality, weighted towards what moves revenue most
    sales_weeks: float  # weeks of sales history (the confidence floor uses this)

    @property
    def missing(self) -> list[str]:
        return [k for k, d in self.drivers.items() if d.missing]

    def __getitem__(self, key: str) -> Driver:
        return self.drivers[key]

    def view(self) -> dict[str, Any]:
        return {
            "as_of": self.as_of.isoformat(),
            "currency": self.currency,
            "half_life_weeks": self.half_life_weeks,
            "quality_score": round(self.score, 3),
            "sales_weeks": round(self.sales_weeks, 1),
            "missing": self.missing,
            "drivers": [d.view(self.currency) for d in self.drivers.values()],
        }


TREE_WEIGHTS = {
    "leads_per_week": 3,
    "qualify_rate": 2,
    "win_rate": 3,
    "one_time_deal_size": 2,
    "retainer_share": 1,
    "retainer_monthly_fee": 1,
    "retainer_churn_monthly": 1,
    "paid_on_time_rate": 1,
    "days_to_get_paid": 1,
    "monthly_costs": 1,
}


class _Fit:
    def __init__(self, as_of: date, half_life_weeks: float, window_weeks: int) -> None:
        self.as_of = as_of
        self.hl = half_life_weeks
        self.since = as_of - timedelta(weeks=window_weeks)
        self.window_weeks = window_weeks

    def w(self, d: date) -> float:
        return float(0.5 ** (max((self.as_of - d).days, 0) / 7 / self.hl))

    def known(self, d: date | None) -> bool:
        """Known on the day we stand: strictly before `as_of`."""
        return d is not None and d < self.as_of

    def recent(self, d: date | None) -> bool:
        return d is not None and self.since <= d < self.as_of

    # -- rates
    def rate(
        self,
        key: str,
        label: str,
        trials: Iterable[tuple[date, bool]],
        *,
        enough: float,
        what: str,
        in_tree: bool = True,
        breakdown: dict[str, float] | None = None,
    ) -> Driver:
        rows = list(trials)
        a, b = PRIOR
        eff = 0.0
        for d, ok in rows:
            weight = self.w(d)
            eff += weight
            a, b = (a + weight, b) if ok else (a, b + weight)
        q = quality([d for d, _ in rows], self.as_of, effective=eff, enough=enough)
        if not rows:
            return Driver(key, label, "share", None, q, f"No {what} yet.", in_tree)
        hits = sum(ok for _, ok in rows)
        note = f"{hits} of {len(rows)} {what}, {_ago(q.weeks_since_last)}."
        return Driver(key, label, "share", Distribution("beta", {"a": a, "b": b}), q, note, in_tree, breakdown or {})

    # -- counts per week
    def per_week(
        self,
        key: str,
        label: str,
        dates: Sequence[date],
        start: date,
        *,
        what: str,
        in_tree: bool = True,
        breakdown: dict[str, float] | None = None,
    ) -> Driver:
        first = max(min([start, *dates]), self.since)
        weeks = math.floor((self.as_of - first).days / 7)
        if weeks < 1:
            q = quality([], self.as_of, effective=0, enough=13)
            return Driver(key, label, "count_per_week", None, q, "Less than a week of history.", in_tree)
        counts = np.zeros(weeks)
        for d in dates:
            i = (self.as_of - d).days // 7
            if self.known(d) and 0 <= i < weeks:
                counts[i] += 1
        wts = 0.5 ** ((np.arange(weeks) + 0.5) / self.hl)
        mean = float((wts * counts).sum() / wts.sum())
        var = float((wts * (counts - mean) ** 2).sum() / wts.sum())
        params = {"shape": 0.5 + float((wts * counts).sum()), "rate": float(wts.sum())}
        if weeks >= 4 and mean > 0 and var > 1.2 * mean:
            params["dispersion"] = mean**2 / (var - mean)  # weeks swing more than chance: negative binomial
        # Every week is an observation here, quiet ones included, so recency is about the history, not the events.
        q = quality(
            [first + timedelta(weeks=i) for i in range(weeks)],
            self.as_of,
            effective=float(wts.sum()),
            enough=13,
            start=first,
        )
        total = int(counts.sum())
        note = f"{total} {what} over the last {weeks} week{'s' * (weeks != 1)} (about {mean:.1f} a week lately)."
        return Driver(
            key, label, "count_per_week", Distribution("gamma_poisson", params), q, note, in_tree, breakdown or {}
        )

    # -- amounts and durations
    def amount(
        self,
        key: str,
        label: str,
        unit: str,
        rows: Iterable[tuple[date, float]],
        *,
        what: str,
        shift: float = 0.0,
        in_tree: bool = True,
    ) -> Driver:
        data = [(d, v) for d, v in rows if v + shift > 0]
        eff = sum(self.w(d) for d, _ in data)
        q = quality([d for d, _ in data], self.as_of, effective=eff, enough=EMPIRICAL_FROM)
        if not data:
            return Driver(key, label, unit, None, q, f"No {what} yet.", in_tree)
        values = np.array([v for _, v in data], dtype=float)
        weights = np.array([self.w(d) for d, _ in data])
        if len(data) >= EMPIRICAL_FROM:
            dist = Distribution("empirical", values=tuple(values.tolist()), weights=tuple(weights.tolist()))
        else:
            logs = np.log(values + shift)
            mu = _wmedian(logs, weights)
            mad = 1.4826 * _wmedian(np.abs(logs - mu), weights)
            # Few points can't show the true spread: lean on a wide spread (0.8) until they can.
            n = len(data)
            sigma = math.sqrt((n * mad**2 + 2 * 0.8**2) / (n + 2))
            dist = Distribution("lognormal", {"mu": mu, "sigma": sigma, "shift": shift})
        med = _wmedian(values, weights)
        note = f"{len(data)} {what}, typical {med:,.0f}, {_ago(q.weeks_since_last)}."
        return Driver(key, label, unit, dist, q, note, in_tree)


def _wmedian(values: np.ndarray, weights: np.ndarray) -> float:
    order = np.argsort(values)
    v, w = values[order], weights[order]
    cum = np.cumsum(w)
    return float(v[np.searchsorted(cum, cum[-1] / 2)])


def _ago(weeks: float | None) -> str:
    if weeks is None:
        return "none yet"
    if weeks < 1:
        return "the latest this week"
    return f"the latest {round(weeks)} week{'s' * (round(weeks) != 1)} ago"


def _top(weights: dict[str, float], n: int = 5) -> dict[str, float]:
    total = sum(weights.values())
    ranked = sorted(weights.items(), key=lambda kv: -kv[1])[:n]
    return {k: round(v / total, 3) for k, v in ranked} if total else {}


def _periods(as_of: date, first: date, since: date, days: int = 30) -> list[tuple[date, date]]:
    """30-day periods back from `as_of`, newest first, only whole ones after `first`."""
    out, end = [], as_of
    while end - timedelta(days=days) >= max(first, since):
        out.append((end - timedelta(days=days), end))
        end -= timedelta(days=days)
    return out


def extract(
    h: History, as_of: date, *, half_life_weeks: float = HALF_LIFE_WEEKS, window_weeks: int = WINDOW_WEEKS
) -> DriverSet:
    """Every driver as known on `as_of` (records dated on or after it are invisible)."""
    f = _Fit(as_of, half_life_weeks, window_weeks)
    out: dict[str, Driver] = {}

    def add(d: Driver) -> None:
        out[d.key] = d

    # Sales and BD
    leads = [x for x in h.leads if f.known(x.arrived)]
    sources: defaultdict[str, float] = defaultdict(float)
    for x in leads:
        if f.recent(x.arrived):
            sources[x.source or "unknown"] += f.w(x.arrived)
    add(
        f.per_week(
            "leads_per_week",
            "New leads a week",
            [x.arrived for x in leads],
            h.started_on,
            what="leads",
            breakdown=_top(sources),
        )
    )
    reach_by = as_of - timedelta(days=REACH_MATURE_DAYS)
    for stage in FUNNEL_STAGES:
        key, label = REACH[stage]
        add(
            f.rate(
                key,
                label,
                (
                    (x.arrived, (on := x.reached_on(stage)) is not None and f.known(on))
                    for x in leads
                    if f.recent(x.arrived) and x.arrived < reach_by
                ),
                enough=30,
                what=f"new contacts at least {REACH_MATURE_DAYS} days old became {stage}s",
                in_tree=False,
            )
        )
    deals_by_lead: dict[int, list[date]] = {}
    for dl in h.deals:
        if dl.lead_key is not None and f.known(dl.created):
            deals_by_lead.setdefault(dl.lead_key, []).append(dl.created)
    mature = as_of - timedelta(days=MATURE_DAYS)
    add(
        f.rate(
            "qualify_rate",
            "Leads that become a deal",
            ((x.arrived, x.key in deals_by_lead) for x in leads if f.recent(x.arrived) and x.arrived < mature),
            enough=30,
            what=f"leads older than {MATURE_DAYS} days turned into a deal",
        )
    )
    closed = [dl for dl in h.deals if f.recent(dl.closed) and dl.won is not None]
    reasons: defaultdict[str, float] = defaultdict(float)
    for dl in closed:
        if not dl.won and dl.closed is not None:
            reasons[(dl.lost_reason or "no reason given")[:60]] += f.w(dl.closed)
    add(
        f.rate(
            "win_rate",
            "Deals won",
            ((dl.closed, bool(dl.won)) for dl in closed if dl.closed),
            enough=20,
            what="closed deals won",
            breakdown=_top(reasons),
        )
    )
    won = [dl for dl in closed if dl.won and dl.closed]
    add(
        f.rate(
            "retainer_share",
            "Won deals that are retainers",
            ((dl.closed, dl.kind in RETAINER_KINDS) for dl in won if dl.closed),
            enough=20,
            what="won deals were retainers",
        )
    )
    add(
        f.amount(
            "one_time_deal_size",
            "One-time deal size",
            "minor",
            ((dl.closed, dl.value_minor) for dl in won if dl.closed and dl.kind not in RETAINER_KINDS),
            what="one-time deals won",
        )
    )
    add(
        f.amount(
            "days_lead_to_deal",
            "Days from lead to won deal",
            "days",
            (
                (dl.closed, (dl.closed - dl.lead_arrived).days)
                for dl in won
                if dl.closed and dl.lead_arrived and dl.closed >= dl.lead_arrived
            ),
            what="won deals traced back to their lead",
            shift=1.0,
            in_tree=False,
        )
    )

    # Retainers
    started = [r for r in h.retainers if f.known(r.started)]
    add(
        f.amount(
            "retainer_monthly_fee",
            "Monthly retainer fee",
            "minor_per_month",
            ((r.started, r.monthly_minor) for r in started if f.recent(r.started)),
            what="retainers started",
        )
    )
    month_trials: list[tuple[date, bool]] = []
    first_retainer = min((r.started for r in started), default=as_of)
    for start, end in _periods(as_of, first_retainer, f.since):
        for r in started:
            ended = r.ended if f.known(r.ended) else None
            if r.started < start and (ended is None or ended >= start):
                month_trials.append((end - timedelta(days=15), ended is not None and ended < end))
    add(
        f.rate(
            "retainer_churn_monthly",
            "Retainers that cancel in a month",
            month_trials,
            enough=24,
            what="retainer-months ended in a cancellation",
        )
    )

    # Billing and collections
    invoices = [i for i in h.invoices if f.known(i.issued) and i.total_minor > 0]
    add(
        f.rate(
            "paid_on_time_rate",
            "Invoices paid on time",
            (
                (i.due, f.known(i.paid_on) and i.paid_on is not None and i.paid_on <= i.due)
                for i in invoices
                if i.due is not None and f.recent(i.due)
            ),
            enough=20,
            what="invoices that fell due were paid on time",
        )
    )
    add(
        f.amount(
            "days_to_get_paid",
            "Days to get paid",
            "days",
            (
                (i.paid_on, (i.paid_on - i.issued).days)
                for i in invoices
                if i.paid_on is not None and f.recent(i.paid_on)
            ),
            what="invoices paid (unpaid ones aren't counted yet)",
            shift=1.0,
        )
    )

    # Finance
    add(_monthly_costs(f, h))
    cash_dates = [d for d, _ in h.cash if f.known(d)]
    cash = sum(v for d, v in h.cash if f.known(d))
    cash_q = quality(cash_dates, as_of, effective=1.0 if cash_dates else 0.0, enough=1.0)
    add(
        Driver(
            "cash_on_hand",
            "Cash today",
            "minor",
            Distribution("fixed", {"value": float(cash)}) if cash_dates else None,
            cash_q,
            "From the books." if cash_dates else "No money recorded in the books yet.",
            in_tree=False,
        )
    )

    # Marketing
    spend = [a for a in h.ads if f.recent(a.day)]
    spent = sum(f.w(a.day) * a.spend_minor for a in spend)
    ad_leads = sum(f.w(a.day) * a.leads for a in spend)
    cpl_q = quality([a.day for a in spend if a.leads], as_of, effective=ad_leads, enough=30)
    add(
        Driver(
            "cost_per_lead",
            "Ad spend per lead",
            "minor_per_lead",
            Distribution("fixed", {"value": spent / ad_leads}) if ad_leads else None,
            cpl_q,
            f"{sum(a.leads for a in spend)} leads from ads for "
            f"{format_money(sum(a.spend_minor for a in spend), h.currency)} spent."
            if ad_leads
            else "No ad leads recorded yet.",
            in_tree=False,
        )
    )
    add(
        f.rate(
            "email_click_rate",
            "Emails clicked",
            ((e.sent, f.known(e.clicked)) for e in h.emails if f.recent(e.sent)),
            enough=200,
            what="emails sent were clicked",
            in_tree=False,
        )
    )

    # Delivery, customer success, calendar
    add(
        f.rate(
            "on_time_delivery",
            "Projects delivered on time",
            (
                (p.due, f.known(p.done) and p.done is not None and p.done <= p.due)
                for p in h.projects
                if f.recent(p.due)
            ),
            enough=10,
            what="projects due were done on time",
            in_tree=False,
        )
    )
    add(
        f.amount(
            "first_response_hours",
            "Hours to first support reply",
            "hours",
            (
                (t.first_response.date(), (t.first_response - t.opened).total_seconds() / 3600)
                for t in h.tickets
                if t.first_response is not None and f.recent(t.first_response.date())
            ),
            what="support tickets answered",
            shift=1.0,
            in_tree=False,
        )
    )
    add(
        f.per_week(
            "meetings_per_week",
            "Meetings a week",
            [d for d in h.meetings if f.known(d)],
            h.started_on,
            what="meetings",
            in_tree=False,
        )
    )
    for key, label, why in (
        ("no_show_rate", "Meetings missed", "The calendar doesn't record yet whether a meeting was held."),
        ("email_reply_rate", "Emails replied to", "Replies aren't linked back to the emails they answer yet."),
    ):
        add(Driver(key, label, "share", None, quality([], as_of, effective=0, enough=1), why, in_tree=False))

    tree = [(out[k].quality.score, w) for k, w in TREE_WEIGHTS.items()]
    score = sum(s * w for s, w in tree) / sum(w for _, w in tree)
    sales = [x.arrived for x in leads] + [dl.created for dl in h.deals if f.known(dl.created)]
    sales_weeks = (as_of - min(sales)).days / 7 if sales else 0.0
    return DriverSet(as_of, h.currency, half_life_weeks, out, score, sales_weeks)


def _monthly_costs(f: _Fit, h: History) -> Driver:
    known = [(d, v) for d, v in h.expenses if f.known(d)]
    if not known:
        q = quality([], f.as_of, effective=0, enough=6)
        return Driver("monthly_costs", "Costs a month", "minor_per_month", None, q, "No costs in the books yet.")
    periods = _periods(f.as_of, min(d for d, _ in known), f.since)
    if not periods:  # under a month of books: what there is, scaled to a month, and plainly thin
        days = max((f.as_of - min(d for d, _ in known)).days, 1)
        periods = [(f.as_of - timedelta(days=days), f.as_of)]
    totals = np.array([sum(v for d, v in known if a <= d < b) * 30 / (b - a).days for a, b in periods], dtype=float)
    wts = np.array([f.w(b - timedelta(days=15)) for _, b in periods])
    mean = float((wts * totals).sum() / wts.sum())
    sd = float(math.sqrt((wts * (totals - mean) ** 2).sum() / wts.sum())) if len(totals) > 1 else 0.25 * mean
    q = quality([a for a, _ in periods], f.as_of, effective=float(wts.sum()), enough=6, start=periods[-1][0])
    note = f"{len(periods)} month{'s' * (len(periods) != 1)} of books, about {mean:,.0f} a month lately."
    return Driver(
        "monthly_costs",
        "Costs a month",
        "minor_per_month",
        Distribution("normal", {"mean": mean, "sd": sd, "floor": 0.0}),
        q,
        note,
    )
