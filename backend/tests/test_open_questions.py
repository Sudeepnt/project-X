"""The four open questions, measured: each answers "not enough data" until its minimum is met, retention reads
subscriptions, the desk shows each country's professionals next to a lawyer's confirmation, and only staff see it."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import update

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine import open_questions as oq
from projectx.spine.billing.models import Subscription
from projectx.spine.tenancy.models import Business
from tests.conftest import new_business
from tests.test_village import _staff

URL = "/api/v1/open-questions"


async def test_only_staff_see_it_and_everything_starts_as_not_enough_data(
    app: Any, services: Services, founder: Any
) -> None:
    assert (await founder.get(URL)).status_code == 403
    staff = await _staff(app, services)
    report = (await staff.get(URL)).json()
    for key in ("retention", "small_models", "village"):
        assert report[key]["verdict"] == "not_enough_data" and report[key]["needs"]
    assert report["retention"]["question"].startswith("Do supervised loops")


async def test_retention_reads_subscriptions_by_age(
    app: Any, services: Services, founder: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(oq, "MIN_COHORT", 2)
    keeps = await new_business(founder, name="Keeps Paying")
    leaves = await new_business(founder, name="Left")
    old = utcnow() - timedelta(days=200)
    async with services.db.session() as s:  # other tests leave older ones in the same database
        before = (await oq.retention(s, utcnow()))["after_12_months"]["businesses"]
        for b, plan in ((keeps, "growth"), (leaves, "free")):
            bid = uuid.UUID(b["id"])
            await s.execute(update(Business).where(Business.id == bid).values(created_at=old))
            await s.execute(update(Subscription).where(Subscription.business_id == bid).values(plan=plan))
    async with services.db.session() as s:
        got = await oq.retention(s, utcnow())
    six = got["after_6_months"]
    assert six["businesses"] >= 2 and six["still_paying"] >= 1 and 0 < six["share"] < 1
    assert six["monthly_churn"] > 0.05 and got["verdict"] == "failing"  # half left inside six months
    assert got["after_12_months"]["businesses"] == before  # these two are not a year old


async def test_the_desk_structure_is_a_lawyers_answer_per_country(app: Any, services: Services, founder: Any) -> None:
    staff = await _staff(app, services)
    assert (
        await founder.put("/api/v1/desk/country-structures/KE", json={"status": "confirmed", "counsel": "x"})
    ).status_code == 403
    assert (await staff.put("/api/v1/desk/country-structures/KENYA", json={"status": "confirmed"})).status_code == 422
    assert (await staff.put("/api/v1/desk/country-structures/KE", json={"status": "maybe"})).status_code == 422
    assert (
        await staff.put("/api/v1/desk/country-structures/KE", json={"status": "confirmed"})
    ).status_code == 422  # no lawyer named

    unreviewed = await staff.put("/api/v1/desk/country-structures/ZA", json={"status": "unreviewed"})
    assert unreviewed.status_code == 200
    ok = await staff.put(
        "/api/v1/desk/country-structures/ke",
        json={"status": "confirmed", "counsel": "Wanjiru & Co", "liability_note": "Each carries its own cover"},
    )
    assert ok.json() == {"country": "KE", "status": "confirmed", "counsel": "Wanjiru & Co"}
    listing = (await staff.get("/api/v1/desk/country-structures")).json()
    assert "software fee" in listing["default_structure"]
    ke = next(i for i in listing["items"] if i["country"] == "KE")
    assert ke["confirmed_on"] is not None and ke["liability_note"].startswith("Each")

    async with services.db.session() as s:
        desk = await oq.desk(s)
    by = {c["country"]: c for c in desk["countries"]}
    assert by["KE"]["structure"] == "confirmed" and by["KE"]["serving_without_confirmation"] is False
    assert (
        by["ZA"]["structure"] == "unreviewed" and by["ZA"]["serving_without_confirmation"] is False
    )  # nobody served yet


async def test_a_country_serving_work_without_a_confirmed_structure_is_flagged(
    services: Services, business: dict[str, Any], founder: Any
) -> None:
    from projectx.spine.desk.models import DeskQueueItem

    async with services.db.session() as s:
        s.add(
            DeskQueueItem(
                request_id=uuid.uuid4(),
                business_id=uuid.UUID(business["id"]),
                kind="tax",
                tier=1,
                country="NG",
                status="open",
                created_at=utcnow(),
            )
        )
    async with services.db.session() as s:
        desk = await oq.desk(s)
    ng = next(c for c in desk["countries"] if c["country"] == "NG")
    assert ng["engagements"] == 1 and ng["serving_without_confirmation"] is True
    assert "NG" in desk["without_confirmation"] and desk["verdict"] == "failing"
