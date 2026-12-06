"""Admin: spare seats found before renewal and the saving recorded; purchases need two quotes above the threshold and
become bills; trips are approved and closed against claims; documents are filed once; backups are made and checked."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from projectx.kernel.time import today_in
from projectx.modules.legal import admin
from projectx.modules.legal.models import Access, Asset
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.test_blueprint_gaps import b


async def _employee(founder: Any, business: dict[str, Any], name: str = "Ana Ruiz") -> str:
    r = await founder.post(
        b(business, "/people/employees"),
        json={
            "name": name,
            "email": f"{uuid.uuid4().hex[:6]}@example.com",
            "role": "Designer",
            "start_date": "2026-01-05",
            "monthly_salary_minor": 100_000,
        },
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def test_spare_seats_are_cut_before_renewal(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    emp = await _employee(founder, business)
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        today = today_in(biz.timezone)
        s.add(
            Asset(
                business_id=bid,
                kind="software",
                name="Figma",
                vendor="Figma",
                cost_minor=60_000,
                currency=biz.currency,
                billing="yearly",
                renews_on=today + timedelta(days=10),
                seats=5,
            )
        )
        s.add(Access(business_id=bid, employee_id=uuid.UUID(emp), system="figma", status="granted"))
    await admin.daily(services, bid)
    await admin.daily(services, bid)
    reviews = (await founder.get(b(business, "/admin/seat-reviews"))).json()["items"]
    assert len(reviews) == 1 and reviews[0]["seats_used"] == 1 and reviews[0]["saving_minor"] == 48_000
    async with services.db.tenant(bid) as s:
        task = await s.scalar(select(Decision).where(Decision.action_type == "admin.cut_seats"))
        assert task is not None
    done = await founder.post(b(business, f"/decisions/{task.id}/approve"), json={"result": {"new_seats": 2}})
    assert done.status_code == 200
    await Worker(services).run_until_idle()
    reviews = (await founder.get(b(business, "/admin/seat-reviews"))).json()["items"]
    assert reviews[0]["status"] == "done" and reviews[0]["saved_minor"] == 36_000


async def test_purchases_need_quotes_and_become_bills_and_assets(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    small = await founder.post(
        b(business, "/admin/purchases"),
        json={
            "item": "Mouse",
            "reason": "Broken",
            "kind": "device",
            "quotes": [{"vendor": "Shop", "amount_minor": 2_000}],
        },
    )
    assert small.json()["status"] == "asked"  # under the threshold one quote will do
    big = await founder.post(
        b(business, "/admin/purchases"),
        json={
            "item": "Laptop",
            "reason": "New hire",
            "kind": "device",
            "quotes": [{"vendor": "StoreA", "amount_minor": 140_000}],
        },
    )
    assert big.json()["status"] == "quoting"
    second = await founder.post(
        b(business, f"/admin/purchases/{big.json()['id']}/quotes"), json={"vendor": "StoreB", "amount_minor": 128_000}
    )
    assert second.json()["status"] == "asked" and second.json()["chosen"]["vendor"] == "StoreB"
    assert (
        await founder.post(b(business, f"/decisions/{second.json()['decision_id']}/approve"), json={})
    ).status_code == 200
    await Worker(services).run_until_idle()
    req = next(
        r for r in (await founder.get(b(business, "/admin/purchases"))).json()["items"] if r["id"] == big.json()["id"]
    )
    assert req["status"] == "approved" and req["bill_id"] and req["asset_id"]
    bills = (await founder.get(b(business, "/finance/bills"))).json()["items"]
    assert any(x["supplier"] == "StoreB" and x["amount_minor"] == 128_000 for x in bills)
    async with services.db.tenant(bid) as s:
        asset = await s.get(Asset, uuid.UUID(req["asset_id"]))
        assert asset is not None and asset.name == "Laptop" and asset.kind == "device"


async def test_trips_close_against_travel_claims(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    emp = await _employee(founder, business, "Kofi Mensah")
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        today = today_in(biz.timezone)
    start, end = today + timedelta(days=5), today + timedelta(days=7)
    t = await founder.post(
        b(business, "/admin/trips"),
        json={
            "employee_id": emp,
            "destination": "Berlin",
            "purpose": "Client workshop",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "budget_minor": 50_000,
        },
    )
    assert t.status_code == 201
    assert (
        await founder.post(b(business, f"/decisions/{t.json()['decision_id']}/approve"), json={})
    ).status_code == 200
    await Worker(services).run_until_idle()
    for amount in (30_000, 25_000):
        c = await founder.post(
            b(business, "/people/claims"),
            json={
                "employee_id": emp,
                "spent_on": start.isoformat(),
                "amount_minor": amount,
                "category": "travel",
                "description": "Hotel and train",
            },
        )
        await founder.post(b(business, f"/people/claims/{c.json()['id']}/decide"), json={"approve": True})
    async with services.db.tenant(bid) as s:
        await s.execute(
            update(admin.Trip).values(start_date=today - timedelta(days=12), end_date=today - timedelta(days=10))
        )
        from projectx.modules.people.hr import ExpenseClaim

        await s.execute(update(ExpenseClaim).values(spent_on=today - timedelta(days=11)))
    await admin.daily(services, bid)
    trip = (await founder.get(b(business, "/admin/trips"))).json()["items"][0]
    assert trip["status"] == "closed" and trip["spent_minor"] == 55_000


async def test_documents_are_filed_once_and_backups_checked(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    files = {"file": ("gst-return-oct.pdf", b"%PDF-1.4 return", "application/pdf")}
    one = await founder.post(b(business, "/admin/documents"), files=files, data={"title": "GST return October"})
    assert one.status_code == 201 and one.json()["folder"] == "tax" and one.json()["keep_until"]
    again = await founder.post(b(business, "/admin/documents"), files=files, data={"title": "copy"})
    assert again.json()["duplicate"] is True and again.json()["id"] == one.json()["id"]
    found = (await founder.get(b(business, "/admin/documents?q=gst"))).json()["items"]
    assert len(found) == 1

    made = await founder.post(b(business, "/admin/backups"))
    assert made.status_code == 201, made.text
    assert made.json()["status"] == "verified" and made.json()["files"] > 0
    listed = (await founder.get(b(business, "/admin/backups"))).json()["items"]
    assert listed[0]["verified_at"]
