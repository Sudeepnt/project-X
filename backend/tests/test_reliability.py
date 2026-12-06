"""Product reliability: monitors go down after two failures (an incident), come back with the minutes down; bugs get a
fix-by date, are flagged when late and timed when shipped; analytics hash users and compute actives, funnel and
retention."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from projectx.kernel.time import utcnow
from projectx.modules.product import reliability as r
from projectx.modules.product.models import Item
from projectx.services import Services
from projectx.spine.incidents import Incident
from projectx.spine.jobs.worker import Worker
from tests.test_blueprint_gaps import b


async def test_a_monitor_goes_down_opens_an_incident_and_recovers(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    bad = await founder.post(b(business, "/product/monitors"), json={"name": "Inside", "url": "http://10.0.0.1/"})
    assert bad.status_code == 422  # private addresses are never fetched
    m = await founder.post(
        b(business, "/product/monitors"),
        json={"name": "Website", "url": "https://shop.example.com/", "every_minutes": 5},
    )
    assert m.status_code == 201
    answers = iter([True, False, False, False, True])

    async def fake(url: str, expect: str | None) -> tuple[bool, int | None, int, str | None]:
        ok = next(answers)
        return ok, 200 if ok else 503, 40, None if ok else "HTTP 503"

    monkeypatch.setattr(r, "PROBE", fake)
    t0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)
    for i in range(5):
        assert await r.check_due(services, bid, t0 + timedelta(minutes=5 * i)) == 1
        if i == 2:
            items = (await founder.get(b(business, "/product/monitors"))).json()["items"]
            assert items[0]["status"] == "down"
    assert await r.check_due(services, bid, t0 + timedelta(minutes=21)) == 0  # not due yet
    items = (await founder.get(b(business, "/product/monitors"))).json()["items"]
    assert items[0]["status"] == "up"
    async with services.db.tenant(bid) as s:
        inc = await s.scalar(select(Incident).where(Incident.kind == "outage"))
        assert inc is not None and "Website is down" in inc.title
        from projectx.spine.ledger.models import LedgerEvent

        back = await s.scalar(select(LedgerEvent).where(LedgerEvent.type == "product.monitor.recovered"))
        assert back is not None and back.data["down_minutes"] == 10


async def test_bugs_get_a_fix_by_date_are_flagged_late_and_timed_when_shipped(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    crash = await founder.post(
        b(business, "/product/items"), json={"title": "App crash on export", "kind": "bug", "description": "Error 500"}
    )
    typo = await founder.post(b(business, "/product/items"), json={"title": "Typo on pricing page", "kind": "bug"})
    bugs = {x["item_id"]: x for x in (await founder.get(b(business, "/product/bugs"))).json()["items"]}
    assert bugs[crash.json()["id"]]["severity"] == "high" and bugs[typo.json()["id"]]["severity"] == "normal"
    low = await founder.put(b(business, f"/product/bugs/{typo.json()['id']}"), json={"severity": "low"})
    assert low.json()["severity"] == "low"

    async with services.db.tenant(bid) as s:
        await s.execute(
            update(Item).where(Item.id == uuid.UUID(crash.json()["id"])).values(created_at=utcnow() - timedelta(days=5))
        )
        await s.execute(
            update(r.BugInfo)
            .where(r.BugInfo.item_id == uuid.UUID(crash.json()["id"]))
            .values(fix_by=(utcnow() - timedelta(days=2)).date())
        )
    await r.daily(services, bid)
    bugs = {x["item_id"]: x for x in (await founder.get(b(business, "/product/bugs"))).json()["items"]}
    assert bugs[crash.json()["id"]]["overdue"] is True

    rel = await founder.post(
        b(business, "/product/releases"),
        json={"version": "1.2.1", "notes": "Export no longer crashes.", "item_ids": [crash.json()["id"]]},
    )
    assert rel.status_code == 201
    await Worker(services).run_until_idle()
    bugs = {x["item_id"]: x for x in (await founder.get(b(business, "/product/bugs"))).json()["items"]}
    assert bugs[crash.json()["id"]]["days_to_fix"] == 5 and bugs[crash.json()["id"]]["overdue"] is False


async def test_analytics_hash_users_and_compute_actives_funnel_and_retention(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    key = (await founder.get(b(business, "/product/analytics/key"))).json()["key"]
    assert (await founder.get(b(business, "/product/analytics/key"))).json()["key"] == key
    await founder.put(b(business, "/product/analytics/funnel"), json={"funnel": ["signed_up", "created_project"]})
    now = utcnow()
    old = (now - timedelta(days=35)).isoformat()
    events = [
        {"name": "signed_up", "user": "u1@example.com", "at": old},
        {"name": "signed_up", "user": "u2@example.com", "at": old},
        {"name": "opened", "user": "u1@example.com", "at": (now - timedelta(days=10)).isoformat()},
        {"name": "signed_up", "user": "u3@example.com"},
        {"name": "created_project", "user": "u3@example.com", "props": {"template": "blank", "nested": {"x": 1}}},
        {"name": "signed_up", "user": "u4@example.com"},
    ]
    res = await client.post(f"/api/v1/public/analytics/{key}", json={"events": events})
    assert res.json() == {"accepted": 6}
    assert (await client.post("/api/v1/public/analytics/pk_nope", json={"events": events[:1]})).status_code == 404

    async with services.db.tenant(bid) as s:
        rows = list((await s.execute(select(r.ProductEvent))).scalars())
        assert all("@" not in e.user_hash for e in rows)
        assert next(e for e in rows if e.name == "created_project").props == {"template": "blank"}
    a = (await founder.get(b(business, "/product/analytics"))).json()
    assert a["daily_active"] == 2 and a["monthly_active"] == 3
    assert a["funnel"] == [{"step": "signed_up", "users": 2}, {"step": "created_project", "users": 1}]
    cohort = next(c for c in a["retention"] if c["joined"])
    assert cohort["joined"] == 2 and cohort["active_week_4"] == 1 and cohort["retention"] == 0.5

    rotated = (await founder.get(b(business, "/product/analytics/key?rotate=true"))).json()["key"]
    assert rotated != key
    assert (await client.post(f"/api/v1/public/analytics/{key}", json={"events": events[:1]})).status_code == 404
    await r.weekly(services, bid)
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(r.AnalyticsSnapshot.id)) is not None
