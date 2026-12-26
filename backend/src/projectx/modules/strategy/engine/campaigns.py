"""Campaign what-ifs: what stopping, scaling or putting money into one campaign (or one channel) would do.

Measured, not guessed. Each campaign's and each channel's share of new contacts comes from the contacts it brought
(the campaign and the platform of their first touch), with recent weeks counting more, as for every other driver. A
campaign with ads has its own cost per lead: what it spent over the leads its ads reported.

The change becomes the engine's ordinary levers, so everything else runs as before:
- stop or scale a campaign: new contacts a week move by its share times the change (stopping a campaign that brings a
  third of them takes a third away); its ad spend moves with it, and so do costs;
- put money into it: the extra spend buys leads at that campaign's own cost per lead, and costs rise by the spend.

Stated guesses, named on the card whenever they are used:
- a campaign's new contacts rise and fall with the effort put into it (twice the effort, twice the contacts);
- more money keeps buying leads at the campaign's own cost per lead, with no diminishing returns;
- its new contacts become subscribers, leads and deals at the business's usual rates.

A campaign that hasn't brought anyone yet, or one that doesn't exist, has nothing measured to go on: the answer says
so instead of giving a number.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from projectx.kernel.money import per_whole
from projectx.modules.strategy.engine.drivers import DriverSet
from projectx.modules.strategy.engine.history import History
from projectx.modules.strategy.engine.montecarlo import WEEKS_PER_MONTH, Spec

HALF_LIFE_WEEKS = 8.0
WINDOW_WEEKS = 52
THIN = 10  # fewer new contacts than this in the window: the share is shown, but called thin
SPEND_DAYS = 28  # "spend a month lately" is the last four weeks, scaled to a month
CHANNEL_NAMES = {"x": "X (Twitter)", "tiktok": "TikTok", "linkedin": "LinkedIn", "youtube": "YouTube"}


def _money(minor: float, currency: str) -> str:
    return f"{currency} {minor / per_whole(currency):,.0f}"


@dataclass(frozen=True)
class Source:
    """A campaign or a channel, and what it has brought."""

    key: str  # "campaign:<id>" or "channel:<platform>"
    kind: Literal["campaign", "channel"]
    name: str
    status: str | None  # a campaign's status (running, paused, ended...); None for a channel
    contacts: int  # new contacts it brought in the window
    share: float  # its share of all new contacts, recent weeks counting more
    spend_per_month_minor: float  # ad spend a month lately (0 when none)
    cost_per_lead_minor: float | None  # ad spend over the leads its ads reported, when it has any

    def view(self, currency: str, per_week: float | None) -> dict[str, Any]:
        return {
            "key": self.key,
            "kind": self.kind,
            "name": self.name,
            "status": self.status,
            "contacts": self.contacts,
            "share": round(self.share, 4),
            "new_contacts_a_week": round(self.share * per_week, 2) if per_week is not None else None,
            "spend_per_month_minor": round(self.spend_per_month_minor),
            "cost_per_lead_minor": round(self.cost_per_lead_minor) if self.cost_per_lead_minor else None,
            "currency": currency,
            "data": "none" if not self.contacts else "thin" if self.contacts < THIN else "measured",
        }


def measure(h: History, as_of: date) -> dict[str, Source]:
    """Every campaign on record and every channel that brought someone, as known on `as_of`."""
    since = as_of - timedelta(weeks=WINDOW_WEEKS)

    def w(d: date) -> float:
        return float(0.5 ** (max((as_of - d).days, 0) / 7 / HALF_LIFE_WEEKS))

    recent = [x for x in h.leads if since <= x.arrived < as_of]
    total = sum(w(x.arrived) for x in recent)
    weight: dict[str, float] = {}
    count: dict[str, int] = {}
    for x in recent:
        for key in (f"campaign:{x.campaign}" if x.campaign else None, f"channel:{x.channel}" if x.channel else None):
            if key:
                weight[key] = weight.get(key, 0.0) + w(x.arrived)
                count[key] = count.get(key, 0) + 1

    spend_since = as_of - timedelta(days=SPEND_DAYS)
    spent: dict[str, float] = {}
    spent_lately: dict[str, float] = {}
    ad_leads: dict[str, float] = {}
    for a in h.campaign_ads:
        if since <= a.day < as_of:
            spent[a.campaign] = spent.get(a.campaign, 0.0) + w(a.day) * a.spend_minor
            ad_leads[a.campaign] = ad_leads.get(a.campaign, 0.0) + w(a.day) * a.leads
            if a.day >= spend_since:
                spent_lately[a.campaign] = spent_lately.get(a.campaign, 0.0) + a.spend_minor

    out: dict[str, Source] = {}
    for camp in h.campaigns.values():
        key = f"campaign:{camp.key}"
        leads = ad_leads.get(camp.key, 0.0)
        out[key] = Source(
            key,
            "campaign",
            camp.name,
            camp.status,
            count.get(key, 0),
            weight.get(key, 0.0) / total if total else 0.0,
            spent_lately.get(camp.key, 0.0) * 30.4 / SPEND_DAYS,
            spent[camp.key] / leads if leads else None,
        )
    for key in sorted(k for k in weight if k.startswith("channel:")):
        platform = key.split(":", 1)[1]
        name = CHANNEL_NAMES.get(platform, platform.replace("_", " ").capitalize())
        out[key] = Source(key, "channel", name, None, count[key], weight[key] / total, 0.0, None)
    return out


def leads_a_week(ds: DriverSet) -> float | None:
    d = ds.drivers.get("leads_per_week")
    if d is None or d.distribution is None:
        return None
    return float(d.distribution.summary()["mean"])


# ---------------------------------------------------------------- a change, made into levers


class CampaignChange(BaseModel):
    source: str = Field(min_length=3, max_length=80, description="a key from GET /engine/campaigns")
    scale: float = Field(default=1.0, ge=0.0, le=10.0, description="0 stops it, 0.5 halves it, 2 doubles it")
    extra_spend_monthly_minor: int = Field(default=0, ge=0, le=10**12, description="more ad money a month")


def describe(ch: CampaignChange, src: Source, currency: str) -> str:
    """One change in plain words, e.g. "Instagram: stopped", "Newsletter growth: twice the effort"."""
    parts = []
    if ch.scale != 1.0:
        parts.append(
            "stopped" if ch.scale == 0 else "twice the effort" if ch.scale == 2 else f"{ch.scale:g} times the effort"
        )
    if ch.extra_spend_monthly_minor:
        parts.append(f"{_money(ch.extra_spend_monthly_minor, currency)} more a month")
    return f"{src.name}: {', '.join(parts) or 'as now'}"


def apply_changes(
    spec: Spec, changes: list[CampaignChange], sources: dict[str, Source], ds: DriverSet
) -> tuple[Spec | None, str]:
    """The question with the campaign changes as levers, or (None, what to tell the person) when it can't be done."""
    if not changes:
        return spec, ""
    if leads_a_week(ds) is None:
        return None, "There are no new contacts on record yet, so there's nothing to measure a campaign against."
    picked = []
    for ch in changes:
        src = sources.get(ch.source)
        if src is None:
            return None, f"There's no campaign or channel '{ch.source}' on record."
        picked.append((ch, src))
    if len({src.kind for _, src in picked}) > 1:
        return None, (
            "Ask about campaigns or about channels, not both at once: a campaign's contacts also count under their "
            "channel."
        )
    cur = ds.currency
    factor, extra_leads, extra_cost = 1.0, 0.0, 0.0
    notes: list[str] = []
    for ch, src in picked:
        if ch.scale != 1.0:
            if not src.contacts:
                return None, f"{src.name} hasn't brought any new contacts yet, so there's nothing measured to change."
            factor += src.share * (ch.scale - 1.0)
            extra_cost += (ch.scale - 1.0) * src.spend_per_month_minor
            what = (
                "stopped"
                if ch.scale == 0
                else f"at {ch.scale:g} times the effort"
                if ch.scale > 1
                else f"cut to {ch.scale:.0%} of the effort"
            )
            notes.append(
                f"{src.name} {what}: today it brings {src.share:.0%} of new contacts; assumed, not measured, that "
                "they rise and fall with the effort put into it."
            )
        if ch.extra_spend_monthly_minor:
            if not src.cost_per_lead_minor:
                return None, (
                    f"There's no ad spend with leads on record for {src.name}, so I can't say what more money would "
                    "buy."
                )
            extra_leads += ch.extra_spend_monthly_minor / src.cost_per_lead_minor / WEEKS_PER_MONTH
            extra_cost += ch.extra_spend_monthly_minor
            notes.append(
                f"{_money(ch.extra_spend_monthly_minor, cur)} more a month on {src.name}: assumed to keep buying leads "
                f"at its own cost per lead ({_money(src.cost_per_lead_minor, cur)}), with no diminishing returns."
            )
    notes.append("New contacts from a campaign are taken to become subscribers, leads and deals at your usual rates.")
    lv = spec.levers
    factors = {**lv.factors, "leads_per_week": min(max(lv.factors.get("leads_per_week", 1.0) * factor, 0.0), 10.0)}
    levers = lv.model_copy(
        update={
            "factors": factors,
            "extra_leads_per_week": min(lv.extra_leads_per_week + extra_leads, 10_000.0),
            "extra_monthly_cost_minor": round(lv.extra_monthly_cost_minor + extra_cost),
        }
    )
    return spec.model_copy(update={"levers": levers, "assumptions": [*spec.assumptions, *notes][:12]}), ""
