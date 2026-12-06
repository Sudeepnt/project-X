"""HR packs: hiring and leaving start checklists that tick themselves from the records; probation and cycle reviews;
required learning; policies acknowledged per version; expense claims through payables; contractor invoices."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import update

from projectx.kernel.time import today_in
from projectx.modules.legal.models import Access
from projectx.modules.people import hr
from projectx.services import Services
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.test_blueprint_gaps import b


async def _hire(founder: Any, business: dict[str, Any], start: str, team: str = "general") -> str:
    res = await founder.post(
        b(business, "/people/employees"),
        json={
            "name": "Meera Iyer",
            "email": f"meera-{uuid.uuid4().hex[:5]}@example.com",
            "role": "Designer",
            "team": team,
            "start_date": start,
            "monthly_salary_minor": 100_000,
        },
    )
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


async def test_onboarding_and_offboarding_checklists_close_from_the_records(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    policy = await founder.post(
        b(business, "/people/policies"), json={"title": "Leave policy", "body": "Twenty days a year, ask first."}
    )
    course = await founder.post(b(business, "/people/courses"), json={"title": "Security basics"})
    assert policy.status_code == course.status_code == 201
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        today = today_in(biz.timezone)
    emp = await _hire(founder, business, (today + timedelta(days=10)).isoformat())
    await Worker(services).run_until_idle()

    lists = (await founder.get(b(business, "/people/checklists"))).json()["items"]
    onboarding = next(c for c in lists if c["kind"] == "onboarding" and c["employee_id"] == emp)
    assert [s["key"] for s in onboarding["steps"]][:2] == ["contracts_signed", "access_ready"]
    learning = (await founder.get(b(business, "/people/learning"))).json()["items"]
    assert [x["course"] for x in learning if x["employee_id"] == emp] == ["Security basics"]
    reviews = (await founder.get(b(business, "/people/reviews"))).json()["items"]
    assert any(r["cycle"] == "probation" and r["employee_id"] == emp for r in reviews)

    # the records prove two steps: accounts set up, policies acknowledged
    async with services.db.tenant(bid) as s:
        await s.execute(update(Access).where(Access.employee_id == uuid.UUID(emp)).values(status="granted"))
    ack = await founder.post(
        b(business, f"/people/policies/{policy.json()['id']}/acknowledge"), json={"employee_id": emp}
    )
    assert ack.status_code == 200
    await hr.daily(services, bid)
    for key in ("contracts_signed", "intro_meetings", "first_goals"):
        r = await founder.post(b(business, f"/people/checklists/{onboarding['id']}/steps/{key}"))
        assert r.status_code == 200
    done = next(
        c for c in (await founder.get(b(business, "/people/checklists"))).json()["items"] if c["id"] == onboarding["id"]
    )
    assert done["status"] == "done"
    assert {s["by"] for s in done["steps"] if s["key"] in ("access_ready", "policies_acknowledged")} == {"records"}

    # a new policy version asks again
    bumped = await founder.put(
        b(business, f"/people/policies/{policy.json()['id']}"), json={"title": "Leave policy", "body": "Now 22 days."}
    )
    assert bumped.json()["version"] == 2
    pols = (await founder.get(b(business, "/people/policies"))).json()["items"]
    assert pols[0]["acknowledged_by"] == []

    last = await founder.post(
        b(business, f"/people/employees/{emp}/last-day"), json={"last_day": (today + timedelta(days=40)).isoformat()}
    )
    assert last.status_code == 200, last.text
    await Worker(services).run_until_idle()
    off = next(
        c for c in (await founder.get(b(business, "/people/checklists"))).json()["items"] if c["kind"] == "offboarding"
    )
    assert off["status"] == "open" and "access_removed" in [s["key"] for s in off["steps"]]


async def test_reviews_need_the_managers_part_with_a_rating(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    emp = await _hire(founder, business, "2026-01-05")
    await Worker(services).run_until_idle()
    review = next(
        r for r in (await founder.get(b(business, "/people/reviews"))).json()["items"] if r["employee_id"] == emp
    )
    mine = await founder.post(b(business, f"/people/reviews/{review['id']}"), json={"self_notes": "Shipped the brand"})
    assert mine.json()["status"] == "open"
    no_rating = await founder.post(b(business, f"/people/reviews/{review['id']}"), json={"manager_notes": "Great"})
    assert no_rating.status_code == 422
    done = await founder.post(
        b(business, f"/people/reviews/{review['id']}"),
        json={"manager_notes": "Great year", "rating": 4, "goals": ["Lead the website"]},
    )
    assert done.json()["status"] == "done" and done.json()["rating"] == 4
    again = await founder.post(b(business, f"/people/reviews/{review['id']}"), json={"self_notes": "x"})
    assert again.status_code == 409


async def test_claims_and_contractor_invoices_are_paid_through_payables(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    emp = await _hire(founder, business, "2026-01-05")
    claim = await founder.post(
        b(business, "/people/claims"),
        json={
            "employee_id": emp,
            "spent_on": "2026-11-20",
            "amount_minor": 4_500,
            "category": "travel",
            "description": "Train to client",
        },
    )
    assert claim.status_code == 201, claim.text
    card_spend = await founder.post(
        b(business, "/people/claims"),
        json={
            "paid_by": "company",
            "spent_on": "2026-11-21",
            "amount_minor": 1_200,
            "category": "software",
            "description": "Font licence",
        },
    )
    ok = await founder.post(b(business, f"/people/claims/{claim.json()['id']}/decide"), json={"approve": True})
    assert ok.json()["status"] == "approved" and ok.json()["bill_id"]
    booked = await founder.post(b(business, f"/people/claims/{card_spend.json()['id']}/decide"), json={"approve": True})
    assert booked.json()["status"] == "paid"
    twice = await founder.post(b(business, f"/people/claims/{claim.json()['id']}/decide"), json={"approve": True})
    assert twice.status_code == 409

    bills = (await founder.get(b(business, "/finance/bills"))).json()["items"]
    reimb = next(x for x in bills if x["category"] == "reimbursement")
    assert (await founder.post(b(business, f"/decisions/{reimb['decision_id']}/approve"), json={})).status_code == 200
    await Worker(services).run_until_idle()
    paid = (await founder.get(b(business, "/people/claims"))).json()["items"]
    assert {c["status"] for c in paid} == {"paid"}

    con = await founder.post(b(business, "/people/contractors"), json={"name": "Kiran Studio", "rate_minor": 2_000})
    inv = await founder.post(
        b(business, f"/people/contractors/{con.json()['id']}/invoices"),
        json={"reference": "KS-7", "hours": 12.5, "due_date": "2026-12-31"},
    )
    assert inv.status_code == 201 and inv.json()["amount_minor"] == 25_000
    no_amount = await founder.post(
        b(business, f"/people/contractors/{con.json()['id']}/invoices"),
        json={"reference": "KS-8", "due_date": "2026-12-31"},
    )
    assert no_amount.status_code == 422
    sheet = (await founder.get(b(business, "/finance/reports/balance-sheet"))).json()
    assert sheet["balanced"] is True
