"""The risk register: found risks are kept from week to week (added, kept, closed when they stop being true,
reopened when they return), people can write risks down, score and own them, and accepted risks come back for
review on their date."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select

from projectx.modules.strategy import risks
from projectx.modules.strategy.models import RiskEntry
from projectx.modules.strategy.service import Risk
from projectx.services import Services

TODAY = date(2026, 12, 7)


async def test_found_risks_are_kept_closed_and_reopened(services: Services, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    runway = Risk("runway", "high", "finance", "Cash lasts about 2 months at this burn.")
    sla = Risk("sla", "medium", "ops", "3 customer(s) waiting past the reply deadline.")
    async with services.db.tenant(bid) as s:
        assert await risks.sync(s, bid, [runway, sla], TODAY) == {"added": 2, "reopened": 0, "closed": 0, "kept": 0}
    async with services.db.tenant(bid) as s:
        week2 = TODAY + timedelta(days=7)
        assert await risks.sync(s, bid, [runway], week2) == {"added": 0, "reopened": 0, "closed": 1, "kept": 1}
        rows = {r.key: r for r in (await s.execute(select(RiskEntry))).scalars()}
        assert rows["runway"].last_seen == week2 and rows["runway"].first_seen == TODAY
        assert rows["sla"].status == "closed" and rows["sla"].closed_reason == "no longer detected"
        assert rows["runway"].severity == "high" and risks.score(rows["runway"]) == 16
    async with services.db.tenant(bid) as s:
        again = await risks.sync(s, bid, [runway, sla], TODAY + timedelta(days=14))
        assert again["reopened"] == 1 and again["added"] == 0  # reopened, not duplicated
        assert len((await s.execute(select(RiskEntry))).scalars().all()) == 2


async def test_people_write_score_own_and_accept_risks(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = business["id"]
    made = await founder.post(
        f"/api/v1/b/{bid}/strategy/risks",
        json={"title": "One customer is 60% of revenue", "module": "finance", "likelihood": 4, "impact": 5},
    )
    assert made.status_code == 201, made.text
    risk = made.json()
    assert risk["source"] == "manual" and risk["score"] == 20 and risk["severity"] == "high"
    assert (await founder.post(f"/api/v1/b/{bid}/strategy/risks", json={"title": "x", "impact": 9})).status_code == 422

    me = (await founder.get("/api/v1/auth/me")).json()["user"]["id"]
    mitigating = await founder.patch(
        f"/api/v1/b/{bid}/strategy/risks/{risk['id']}",
        json={"status": "mitigating", "mitigation": "Sign two more clients this quarter", "owner_user_id": me},
    )
    assert mitigating.json()["status"] == "mitigating" and mitigating.json()["owner_user_id"] == me
    lowered = await founder.patch(f"/api/v1/b/{bid}/strategy/risks/{risk['id']}", json={"likelihood": 2, "impact": 2})
    assert lowered.json()["severity"] == "low"
    bad = await founder.patch(f"/api/v1/b/{bid}/strategy/risks/{risk['id']}", json={"status": "bogus"})
    assert bad.status_code == 422

    listing = (await founder.get(f"/api/v1/b/{bid}/strategy/risks")).json()
    assert [i["id"] for i in listing["items"]] == [risk["id"]] and listing["summary"]["open"] == 1
    assert listing["summary"]["unowned"] == 0

    await founder.patch(f"/api/v1/b/{bid}/strategy/risks/{risk['id']}", json={"status": "accepted", "review_days": 30})
    accepted = (await founder.get(f"/api/v1/b/{bid}/strategy/risks")).json()["items"][0]
    assert accepted["status"] == "accepted" and accepted["review_by"] is not None

    # an accepted risk that is still true comes back once its review date has passed
    f = Risk("manual-like", "low", "finance", "x")
    async with services.db.tenant(uuid.UUID(bid)) as s:
        row = await risks.get(s, uuid.UUID(risk["id"]))
        row.key, row.source = "manual-like", "found"
        later = date.fromisoformat(accepted["review_by"]) + timedelta(days=1)
        assert (await risks.sync(s, uuid.UUID(bid), [f], later))["reopened"] == 1
        assert row.status == "open" and row.review_by is None

    closed = await founder.patch(
        f"/api/v1/b/{bid}/strategy/risks/{risk['id']}", json={"status": "closed", "reason": "client base widened"}
    )
    assert closed.json()["closed_reason"] == "client base widened"
    assert (await founder.get(f"/api/v1/b/{bid}/strategy/risks")).json()["items"] == []
    shown = (await founder.get(f"/api/v1/b/{bid}/strategy/risks?include_closed=true")).json()["items"]
    assert len(shown) == 1


async def test_the_weekly_review_feeds_the_register(services: Services, founder: Any, business: dict[str, Any]) -> None:
    from projectx.modules.strategy import service as strategy

    bid = uuid.UUID(business["id"])
    await strategy.weekly(services, bid)  # a fresh business has nothing wrong: nothing is registered
    listing = (await founder.get(f"/api/v1/b/{bid}/strategy/risks")).json()
    assert listing["summary"]["open"] == 0
