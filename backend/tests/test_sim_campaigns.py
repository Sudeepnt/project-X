"""Campaign what-ifs: each campaign's and channel's share of new contacts is measured from the contacts it brought,
and stopping, scaling or putting money into one runs next to carrying on as now."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from projectx.modules.gtm.models.ads import AdAccount, AdCampaign, AdMetricDaily
from projectx.modules.gtm.models.strategy import Campaign
from projectx.modules.gtm.models.strategy import Goal as GtmGoal
from projectx.modules.strategy.engine.campaigns import CampaignChange, apply_changes, measure
from projectx.modules.strategy.engine.converse import CampaignDraft, Draft, to_spec
from projectx.modules.strategy.engine.history import CampaignAdDay, CampaignRec, History, Lead
from projectx.modules.strategy.engine.montecarlo import WEEKS_PER_MONTH, Goal, Spec, simulate
from projectx.modules.strategy.engine.run import compare
from projectx.services import Services
from projectx.spine.twin.models import Contact
from tests.test_sim_engine import START, fixed, make_ds

AS_OF = date(2026, 11, 30)


def history() -> History:
    """Eight weeks: 60 new contacts from campaign A on Instagram, 40 from campaign B by the newsletter; A runs ads that
    spend 1,000 a day for two leads a day; C has brought nobody yet."""
    h = History(currency="USD", started_on=date(2026, 1, 1))
    for i in range(100):
        arrived = AS_OF - timedelta(days=1 + (i * 56) // 100)
        a = i % 5 < 3
        h.leads.append(Lead(i, arrived, "landing_page", (), "A" if a else "B", "instagram" if a else "newsletter"))
    h.campaigns = {k: CampaignRec(k, f"Campaign {k}", "running", "newsletter_growth") for k in "ABC"}
    h.campaign_ads = [CampaignAdDay("A", AS_OF - timedelta(days=d), 1_000, 2) for d in range(1, 29)]
    return h


def ds() -> Any:
    return make_ds(leads_per_week=fixed(12.5), reach_subscriber=fixed(0.9), reach_lead=fixed(0.3))


def test_each_campaign_and_channel_is_measured_from_the_contacts_it_brought() -> None:
    s = measure(history(), AS_OF)
    assert s["campaign:A"].share == pytest.approx(0.6, abs=0.03) and s["campaign:A"].contacts == 60
    assert s["campaign:B"].share == pytest.approx(0.4, abs=0.03)
    assert s["channel:instagram"].share == pytest.approx(s["campaign:A"].share)  # the same contacts, by platform
    assert s["channel:newsletter"].name == "Newsletter" and s["channel:newsletter"].kind == "channel"
    assert s["campaign:A"].cost_per_lead_minor == pytest.approx(500)
    assert s["campaign:A"].spend_per_month_minor == pytest.approx(30_400)
    assert s["campaign:B"].cost_per_lead_minor is None and s["campaign:B"].spend_per_month_minor == 0
    c = s["campaign:C"].view("USD", 12.5)
    assert c["contacts"] == 0 and c["data"] == "none" and c["new_contacts_a_week"] == 0
    assert s["campaign:A"].view("USD", 12.5)["new_contacts_a_week"] == pytest.approx(7.5, abs=0.4)


def test_stopping_scaling_and_paying_become_levers_with_their_guesses_named() -> None:
    sources = measure(history(), AS_OF)
    share_a = sources["campaign:A"].share
    spec, reply = apply_changes(Spec(months=3), [CampaignChange(source="campaign:A", scale=0)], sources, ds())
    assert spec is not None and reply == ""
    assert spec.levers.factors["leads_per_week"] == pytest.approx(1 - share_a)
    assert spec.levers.extra_monthly_cost_minor == -30_400  # its ad spend stops too
    assert any("assumed, not measured" in a for a in spec.assumptions)
    doubled, _ = apply_changes(Spec(months=3), [CampaignChange(source="campaign:B", scale=2)], sources, ds())
    assert doubled is not None
    assert doubled.levers.factors["leads_per_week"] == pytest.approx(1 + sources["campaign:B"].share)
    paid, _ = apply_changes(
        Spec(months=3), [CampaignChange(source="campaign:A", extra_spend_monthly_minor=50_000)], sources, ds()
    )
    assert paid is not None
    assert paid.levers.extra_leads_per_week == pytest.approx(50_000 / 500 / WEEKS_PER_MONTH)
    assert paid.levers.extra_monthly_cost_minor == 50_000
    assert any("no diminishing returns" in a for a in paid.assumptions)


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ([CampaignChange(source="campaign:Z", scale=0)], "no campaign or channel"),
        ([CampaignChange(source="campaign:C", scale=2)], "hasn't brought any new contacts"),
        ([CampaignChange(source="campaign:B", extra_spend_monthly_minor=10_000)], "no ad spend with leads"),
        (
            [CampaignChange(source="campaign:A", scale=0), CampaignChange(source="channel:instagram", scale=2)],
            "not both at once",
        ),
    ],
)
def test_what_cant_be_measured_is_said_not_guessed(changes: list[CampaignChange], says: str) -> None:
    spec, reply = apply_changes(Spec(months=3), changes, measure(history(), AS_OF), ds())
    assert spec is None and says in reply


def test_no_new_contacts_on_record_means_nothing_to_measure_against() -> None:
    sources = measure(history(), AS_OF)
    spec, reply = apply_changes(
        Spec(months=3), [CampaignChange(source="campaign:A", scale=0)], sources, make_ds(leads_per_week=None)
    )
    assert spec is None and "no new contacts" in reply


def test_a_what_if_runs_next_to_carrying_on_as_now() -> None:
    sources = measure(history(), AS_OF)
    goal = Goal(kind="new_subscribers", target=100, by_month=3, label="100 new subscribers")
    spec, _ = apply_changes(Spec(months=3, goals=[goal]), [CampaignChange(source="campaign:A", scale=0)], sources, ds())
    assert spec is not None
    before, after = simulate(ds(), START, Spec(months=3, goals=[goal])), simulate(ds(), START, spec)
    ratio = after.total("leads").mean() / before.total("leads").mean()
    assert ratio == pytest.approx(1 - sources["campaign:A"].share, abs=0.03)
    cmp = compare(ds(), START, spec)
    assert cmp is not None
    assert cmp["typical"]["leads"]["after"] < cmp["typical"]["leads"]["before"] * 0.5
    goal_change = cmp["goals"][0]
    assert goal_change["before"] > 0.9 and goal_change["after"] < 0.05  # about 146 expected without it, 58 with
    assert cmp["text"].startswith("Compared with carrying on as now, over the next 3 months: new contacts about")
    assert "100 new subscribers" in cmp["text"] and "likely instead of" in cmp["text"]
    assert compare(ds(), START, Spec(months=3, goals=[goal])) is None  # nothing changed: nothing to compare


def test_plain_words_name_campaigns_and_channels() -> None:
    sources = measure(history(), AS_OF)
    draft = Draft(understood="x", months=3, campaigns=[CampaignDraft(name="campaign a", scale=0)])
    spec, reply = to_spec(draft, ds(), sources)
    assert spec is not None and reply == "" and spec.levers.factors["leads_per_week"] < 0.5
    assert not spec.goals  # a campaign question isn't turned into "never run out of cash"
    unknown = Draft(understood="x", campaigns=[CampaignDraft(name="Facebook", scale=0)])
    spec, reply = to_spec(unknown, ds(), sources)
    assert spec is None and "Campaign A" in reply and "Instagram" in reply


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("What if we stop the Instagram campaign?", [("Instagram", 0.0, 0)]),
        (
            "Pause Twitter and double the newsletter growth campaign",
            [("Newsletter growth", 2.0, 0), ("X (Twitter)", 0.0, 0)],
        ),
        ("What if we put 50% more effort on LinkedIn?", [("LinkedIn", 1.5, 0)]),
        ("What if we cut TikTok by half?", [("TikTok", 0.5, 0)]),
        ("Run Instagram twice as hard", [("Instagram", 2.0, 0)]),
        ("Put 20,000 more a month into the Instagram campaign", [("Instagram", 1.0, 2_000_000)]),
        ("What if we start a YouTube campaign?", [("youtube", 1.0, 0)]),
        ("How is Instagram doing?", []),
        ("What if we get 30% more leads?", []),
    ],
)
def test_the_built_in_reader_finds_campaign_changes(text: str, want: list[tuple[str, float, int]]) -> None:
    from projectx.modules.strategy.engine.converse import _campaign_changes

    names = ["Newsletter growth", "Instagram", "LinkedIn", "TikTok", "X (Twitter)"]
    got = [(c["name"], c["scale"], c["extra_spend_monthly_minor"]) for c in _campaign_changes(text, names, "INR")]
    assert got == want


def test_a_campaign_that_hasnt_run_has_nothing_to_go_on_and_unchanged_odds_say_so() -> None:
    sources = measure(history(), AS_OF)
    spec, reply = to_spec(Draft(understood="x", campaigns=[CampaignDraft(name="youtube")]), ds(), sources)
    assert spec is None and "hasn't run yet has nothing measured to go on" in reply
    far = Goal(kind="new_subscribers", target=5_000, by_month=2, label="5,000 subscribers")
    changed, _ = apply_changes(
        Spec(months=2, goals=[far]), [CampaignChange(source="campaign:B", scale=0)], sources, ds()
    )
    assert changed is not None
    cmp = compare(ds(), START, changed)
    assert cmp is not None and "5,000 subscribers 0% likely either way" in cmp["text"]


# ---------------------------------------------------------------- against a real business


async def seed(services: Services, bid: uuid.UUID) -> dict[str, uuid.UUID]:
    """Two running campaigns: "Instagram reels" brings 3 in 5 new contacts and runs ads; "Newsletter swaps" brings
    the rest. Eight weeks of contacts, a subscriber goal."""
    now = datetime.now(UTC)
    ids: dict[str, uuid.UUID] = {}
    async with services.db.tenant(bid) as s:
        for name, playbook in (("Instagram reels", "always_on_organic"), ("Newsletter swaps", "newsletter_growth")):
            c = Campaign(business_id=bid, playbook_key=playbook, name=name, status="running")
            s.add(c)
            await s.flush()
            ids[name] = c.id
        for i in range(80):
            reels = i % 5 < 3
            s.add(
                Contact(
                    business_id=bid,
                    stage="subscriber",
                    source="landing_page",
                    created_at=now - timedelta(days=56 - (i * 55) // 80),
                    first_campaign_id=ids["Instagram reels" if reels else "Newsletter swaps"],
                    first_touch={"platform": "instagram" if reels else "newsletter"},
                )
            )
        account = AdAccount(business_id=bid, platform="meta", external_id="act_1", name="Ads", currency="INR")
        s.add(account)
        await s.flush()
        ad = AdCampaign(
            business_id=bid,
            ad_account_id=account.id,
            campaign_id=ids["Instagram reels"],
            platform="meta",
            name="Reels boost",
            status="active",
        )
        s.add(ad)
        await s.flush()
        for d in range(1, 29):
            s.add(
                AdMetricDaily(
                    business_id=bid,
                    ad_campaign_id=ad.id,
                    day=(now - timedelta(days=d)).date(),
                    spend_minor=50_000,
                    leads=1,
                )
            )
        today = now.date()
        s.add(
            GtmGoal(
                business_id=bid,
                type="demand",
                title="70 new subscribers",
                metric="new_subscribers",
                unit="count",
                target_value=70,
                current_value=0,
                start_date=today,
                deadline=today + timedelta(days=61),
                currency="INR",
                status="active",
            )
        )
    return ids


async def test_a_founder_sees_what_each_campaign_brings_and_what_stopping_one_would_do(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    ids = await seed(services, bid)
    listed = (await founder.get(f"/api/v1/b/{bid}/strategy/engine/campaigns")).json()
    items = {i["name"]: i for i in listed["items"]}
    reels = items["Instagram reels"]
    assert reels["key"] == f"campaign:{ids['Instagram reels']}" and reels["share"] == pytest.approx(0.6, abs=0.06)
    assert reels["cost_per_lead_minor"] == 50_000  # 50,000 a day for one lead a day
    assert reels["spend_per_month_minor"] == pytest.approx(1_520_000, rel=0.06)  # the last four weeks, as a month
    assert items["Newsletter swaps"]["cost_per_lead_minor"] is None
    assert items["Instagram"]["kind"] == "channel" and listed["new_contacts_a_week"] > 5

    what_if = await founder.post(
        f"/api/v1/b/{bid}/strategy/engine/campaigns/what-if",
        json={"changes": [{"source": reels["key"], "scale": 0}]},
    )
    assert what_if.status_code == 200, what_if.text
    body = what_if.json()
    assert body["spec"]["months"] == 2 and body["spec"]["goals"][0]["kind"] == "new_subscribers"  # the active goal
    compared = body["compared"]
    assert compared["typical"]["leads"]["after"] < compared["typical"]["leads"]["before"] * 0.6
    assert compared["goals"][0]["after"] < compared["goals"][0]["before"]
    assert body["card"]["lines"][1].startswith("Compared with carrying on as now")
    assert body["card"]["summary"]  # stored like any run
    runs = (await founder.get(f"/api/v1/b/{bid}/strategy/simulations")).json()["items"]
    assert runs[0]["asked"] == "Instagram reels: stopped"

    refused = (
        await founder.post(
            f"/api/v1/b/{bid}/strategy/engine/campaigns/what-if",
            json={"changes": [{"source": items["Newsletter swaps"]["key"], "extra_spend_monthly_minor": 1_000_000}]},
        )
    ).json()
    assert refused["status"] == "asked" and "no ad spend with leads" in refused["reply"]

    asked = (
        await founder.post(
            f"/api/v1/b/{bid}/strategy/engine/ask",
            json={"text": "What if we put 10,000 more a month into the Instagram reels campaign for 2 months?"},
        )
    ).json()
    assert asked["status"] == "done", asked
    levers = asked["spec"]["levers"]
    assert levers["extra_monthly_cost_minor"] == 1_000_000
    assert levers["extra_leads_per_week"] == pytest.approx(1_000_000 / 50_000 / WEEKS_PER_MONTH, rel=0.01)
    assert asked["compared"]["typical"]["leads"]["after"] > asked["compared"]["typical"]["leads"]["before"]
