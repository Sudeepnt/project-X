"""What is already on its way: the part of the months ahead that doesn't have to be guessed.

A forecast that starts from averages alone treats a business with an empty order book the same as one with ten offers
out. This file reads, from the same records and as known on the day, what is already settled or in progress:

- Deals still open, each with its own amount, and recent contacts that haven't become a deal yet. How long your won
  deals took says when they would close; how long won and lost ones stayed open says how a deal's chance fades with
  its age. An open deal older than any you have won is left out, and that is said.
- New contacts pay later, not the week they arrive: a win lands after the days your wins have taken.
- Work sold and billed by milestone, or on an invoice that is written and not sent: billed when it falls due.
- Bills, tax and pay already booked and not paid: they leave the bank when they fall due.
- People who join or leave: their pay from that month, but only when pay is part of the books already.
- Prices rising where the business is, when that figure is known: costs grow with it.

Nothing here is a guess: with too few closed deals to tell how long one takes, the pipeline is left out of the run
and the simulation carries on from averages, as it says.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np

from projectx.kernel.money import format_money
from projectx.modules.strategy.engine.history import RETAINER_KINDS, DealRec, History

MONTH = 30.4
MIN_WON = 5  # won deals needed before "how long does a deal take" means anything
MIN_LAG_DAYS = 3.0  # quicker than this and a sale is made on the spot: there is no pipeline to speak of
STALE = 1.5  # an open deal this many times older than your slowest win isn't counted
MAX_LAG_MONTHS = 24
WINDOW_DAYS = 728
MAX_OPEN = 400


def _landing(days: np.ndarray, weights: np.ndarray, *, spread: bool) -> tuple[float, ...]:
    """The share landing in each month from now. `spread`: the clock starts anywhere inside the first month."""
    out = np.zeros(MAX_LAG_MONTHS + 2)
    total = weights.sum()
    for d, w in zip(days / MONTH, weights / total, strict=True):
        whole = min(int(d), MAX_LAG_MONTHS)
        part = min(d - whole, 1.0) if spread else 0.0
        out[whole] += w * (1 - part)
        out[whole + 1] += w * part
    last = int(np.flatnonzero(out)[-1]) + 1
    return tuple(float(x) for x in out[:last])


@dataclass(frozen=True)
class OpenDeal:
    value_minor: int
    retainer: bool
    held_if_won: float  # share of won deals that were still open at this age
    held_if_lost: float  # the same for lost ones
    waits: tuple[int, ...]  # months from now in which a win of this age has landed, each as likely


@dataclass(frozen=True)
class Waiting:
    """Recent contacts with no deal yet, a week's worth at a time."""

    count: int
    held: float  # share of contacts who became a deal that hadn't by this age
    lands: tuple[float, ...]


@dataclass(frozen=True)
class Pipeline:
    lag: tuple[float, ...]  # share of a month's new contacts' wins that land 0, 1, 2... months later
    typical_days: float
    from_wins: int
    open_deals: tuple[OpenDeal, ...] = ()
    waiting: tuple[Waiting, ...] = ()
    stale: int = 0


@dataclass(frozen=True)
class Ahead:
    pipeline: Pipeline | None = None
    open_count: int = 0
    open_minor: int = 0
    sold: tuple[tuple[int, int], ...] = ()  # (month from now, amount): sold, billed then
    by_milestone: float = 0.0  # the share of one-time sales that is billed in parts later
    milestone_lag: tuple[float, ...] = (1.0,)
    owed: tuple[tuple[int, int], ...] = ()  # (month from now, amount) that leaves the bank
    pay: tuple[tuple[int, int], ...] = ()  # (month from now, change in costs a month from then on)
    joins: int = 0
    leaves: int = 0
    leaves_uncounted: int = 0
    prices_per_year: float | None = None
    prices_note: str = ""
    ending: tuple[tuple[int, int], ...] = ()  # signed customer contracts that end: (month, value)
    money_notes: tuple[str, ...] = ()  # what was turned into this currency, and what was left out

    def notes(self, months: int, currency: str) -> list[str]:
        """What this run knew about the months ahead, in plain words."""
        out: list[str] = list(self.money_notes)
        p = self.pipeline
        if p is not None and (p.open_deals or p.waiting):
            n, waiting = len(p.open_deals), sum(w.count for w in p.waiting)
            parts = []
            if n:
                worth = sum(d.value_minor for d in p.open_deals)
                parts.append(f"{n} open deal{'s' * (n != 1)} worth {format_money(worth, currency)}")
            if waiting:
                parts.append(f"{waiting} recent contact{'s' * (waiting != 1)} with no deal yet")
            out.append(
                f"Counted what is in progress: {' and '.join(parts)}. A won deal takes about "
                f"{p.typical_days:,.0f} days from first contact."
            )
        if p is not None and p.stale:
            out.append(
                f"{p.stale} open deal{'s' * (p.stale != 1)} left out: open for much longer than any deal you have won."
            )
        if p is None and self.open_count:
            out.append(
                f"{self.open_count} open deal{'s' * (self.open_count != 1)} not counted yet: it takes {MIN_WON} won "
                "deals to tell how long one takes."
            )
        sold = sum(v for m, v in self.sold if m < months)
        if sold:
            out.append(f"Counted {format_money(sold, currency)} of work already sold and not billed yet.")
        owed = sum(v for m, v in self.owed if m < months)
        if owed > 0:
            out.append(f"Counted {format_money(owed, currency)} of bills, pay and tax still to be paid.")
        near = [v for m, v in self.pay if m < months]
        if self.joins and any(v > 0 for v in near):
            each = sum(v for v in near if v > 0)
            out.append(f"Counted people who join: {format_money(each, currency)} more pay a month once they have.")
        if self.leaves and any(v < 0 for v in near):
            less = -sum(v for v in near if v < 0)
            out.append(f"Counted people who leave: {format_money(less, currency)} less pay a month once they have.")
        if self.leaves_uncounted:
            out.append("Someone is leaving, but pay isn't in the books, so costs are left as they are.")
        ends = [v for m, v in self.ending if m < months]
        if ends:
            one = len(ends) == 1
            in_all = f" worth {format_money(sum(ends), currency)}" if sum(ends) else ""
            out.append(
                f"{len(ends)} customer contract{'' if one else 's'}{in_all} end{'s' * one} in this time. "
                f"{'It is' if one else 'They are'} taken to renew or stop as often as your customers usually do."
            )
        if self.prices_per_year is not None and months >= 6:
            out.append(
                f"Costs grow {self.prices_per_year:.1%} a year, as prices do where you are ({self.prices_note})."
            )
        return out


NOTHING = Ahead()


def _month(day: date, as_of: date) -> int:
    return max(int((day - as_of).days / MONTH), 0)


def look(h: History, as_of: date, half_life_weeks: float) -> Ahead:
    """Everything already on its way, as known the day before `as_of`."""
    pipeline, open_now = _pipeline(h, as_of, half_life_weeks)
    sold, share, lag = _sold(h, as_of)
    pay, joins, leaves, uncounted = _people(h, as_of)
    return Ahead(
        pipeline=pipeline,
        open_count=len(open_now),
        open_minor=sum(d.value_minor for d in open_now),
        sold=sold,
        by_milestone=share,
        milestone_lag=lag,
        owed=_owed(h, as_of),
        pay=pay,
        joins=joins,
        leaves=leaves,
        leaves_uncounted=uncounted,
        prices_per_year=h.prices_per_year,
        prices_note=h.prices_note,
        money_notes=tuple(h.money_notes),
        ending=tuple(
            (_month(c.ends, as_of), c.value_minor)
            for c in h.contracts
            if c.known < as_of and c.ends >= as_of and not c.renews
        ),
    )


def _pipeline(h: History, as_of: date, half_life_weeks: float) -> tuple[Pipeline | None, list[DealRec]]:
    open_now = [d for d in h.deals if d.created < as_of and (d.closed is None or d.closed >= as_of)]
    recent = [d for d in h.deals if d.closed is not None and 0 < (as_of - d.closed).days <= WINDOW_DAYS]
    won = [d for d in recent if d.won and d.closed is not None]
    lost = [d for d in recent if d.won is False and d.closed is not None]
    traced = [
        d for d in won if d.closed and d.lead_arrived and d.closed >= d.lead_arrived and d.created >= d.lead_arrived
    ]
    if len(traced) < MIN_WON:
        return None, open_now

    def weight(d: DealRec) -> float:
        assert d.closed is not None
        return float(0.5 ** ((as_of - d.closed).days / 7 / half_life_weeks))

    def span(d: DealRec) -> int:
        assert d.closed is not None
        return max((d.closed - d.created).days, 0)

    total = np.array([(d.closed - d.lead_arrived).days for d in traced if d.closed and d.lead_arrived], dtype=float)
    weights = np.array([weight(d) for d in traced])
    order = np.argsort(total)
    typical = float(total[order][np.searchsorted(np.cumsum(weights[order]), weights.sum() / 2)])
    if typical < MIN_LAG_DAYS:
        return None, open_now

    # Deals still open: how often a won (or lost) deal was still open at this age, and when it then closed.
    took = np.array([span(d) for d in won], dtype=float)
    gone = np.array([span(d) for d in lost], dtype=float)
    slowest, middle = float(took.max()), float(np.median(took))
    kept, stale = [], 0
    for d in sorted(open_now, key=lambda d: -d.value_minor)[:MAX_OPEN]:
        age = (as_of - d.created).days
        if age > max(slowest * STALE, slowest + 14):
            stale += 1
            continue
        still = took[took >= age]
        expected = (d.expected - as_of).days if d.expected else 0  # the seller's own date, when it is later
        left = (still - age) if len(still) else np.array([middle])
        kept.append(
            OpenDeal(
                value_minor=d.value_minor,
                retainer=d.kind in RETAINER_KINDS,
                held_if_won=(len(still) + 0.5) / (len(took) + 1),
                held_if_lost=((gone >= age).sum() + 0.5) / (len(gone) + 1) if len(gone) >= MIN_WON else 1.0,
                waits=tuple(int(max(x, expected) / MONTH) for x in left[:200]),
            )
        )

    # Recent contacts who haven't become a deal: some still will.
    has_deal = {d.lead_key for d in h.deals if d.lead_key is not None and d.created < as_of}
    to_deal = np.array(
        [(d.created - d.lead_arrived).days for d in h.deals if d.lead_arrived and d.lead_arrived <= d.created < as_of],
        dtype=float,
    )
    first = np.array([(d.created - d.lead_arrived).days for d in traced if d.lead_arrived], dtype=float)
    by_week: dict[int, int] = {}
    longest = float(to_deal.max()) if len(to_deal) else 0.0
    for x in h.leads:
        age = (as_of - x.arrived).days
        if 0 < age <= min(longest, WINDOW_DAYS) and x.key not in has_deal:
            by_week[(age - 1) // 7] = by_week.get((age - 1) // 7, 0) + 1
    waiting = []
    for week, count in sorted(by_week.items()):
        age = week * 7 + 4
        later = first >= age
        if not later.any():
            continue
        waiting.append(
            Waiting(
                count=count,
                held=float((to_deal >= age).mean()),
                lands=_landing(np.maximum(total[later] - age, 0), weights[later], spread=False),
            )
        )
    return (
        Pipeline(
            lag=_landing(total, weights, spread=True),
            typical_days=typical,
            from_wins=len(traced),
            open_deals=tuple(kept),
            waiting=tuple(waiting),
            stale=stale,
        ),
        open_now,
    )


def _sold(h: History, as_of: date) -> tuple[tuple[tuple[int, int], ...], float, tuple[float, ...]]:
    ahead: dict[int, int] = {}
    parts = [s for s in h.sold if s.known < as_of]
    for s in parts:
        if s.billed is None or s.billed >= as_of:
            m = _month(s.due, as_of)
            ahead[m] = ahead.get(m, 0) + s.amount_minor
    # How much of what is sold is billed in parts, and how long after the start each part is.
    past = [s for s in parts if s.milestone and (as_of - s.known).days <= WINDOW_DAYS]
    if not past:
        return tuple(sorted(ahead.items())), 0.0, (1.0,)
    since = min(s.known for s in past)
    one_time = sum(
        d.value_minor for d in h.deals
        if d.won and d.closed and since <= d.closed < as_of and d.kind not in RETAINER_KINDS
    )  # fmt: skip
    share = min(sum(s.amount_minor for s in past) / one_time, 1.0) if one_time else 0.0
    days = np.array([max(((s.billed or s.due) - s.known).days, 0) for s in past], dtype=float)
    lag = _landing(days, np.array([float(s.amount_minor) for s in past]), spread=True)
    return tuple(sorted(ahead.items())), share, lag


def _owed(h: History, as_of: date) -> tuple[tuple[int, int], ...]:
    """The books say how much is owed; the bills say when. What no bill covers (tax set aside) leaves next month."""
    total = sum(v for d, v in h.owing if d < as_of)
    if total <= 0:
        return ()
    out: dict[int, int] = {}
    left = total
    for b in sorted((b for b in h.bills if b.known < as_of), key=lambda b: b.due):
        if b.paid_on is not None and b.paid_on < as_of:
            continue
        part = min(b.amount_minor, left)
        if part <= 0:
            break
        m = _month(b.due, as_of)
        out[m] = out.get(m, 0) + part
        left -= part
    if left > 0:
        out[1] = out.get(1, 0) + left
    return tuple(sorted(out.items()))


def _people(h: History, as_of: date) -> tuple[tuple[tuple[int, int], ...], int, int, int]:
    paid_here = any(0 < (as_of - d).days <= 62 for d in h.payroll)
    steps: dict[int, int] = {}
    joins = leaves = uncounted = 0
    for p in h.people:
        if p.known >= as_of or not p.monthly_minor:
            continue
        if p.start >= as_of:
            m = _month(p.start, as_of)
            steps[m] = steps.get(m, 0) + p.monthly_minor
            joins += 1
        if p.end is not None and p.end >= as_of:
            if p.start < as_of and not paid_here:
                uncounted += 1
                continue
            m = _month(p.end, as_of) + 1
            steps[m] = steps.get(m, 0) - p.monthly_minor
            leaves += 1
    return tuple(sorted(steps.items())), joins, leaves, uncounted
