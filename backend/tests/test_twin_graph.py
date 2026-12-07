"""The twin as one connected picture: the map, one customer's whole story, and every deadline."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select

from projectx.db.base import Base
from projectx.kernel.time import utcnow
from projectx.modules.compliance.service import ComplianceItem, Licence
from projectx.modules.finance.models import Bill, Invoice, TaxFiling
from projectx.modules.finance.payments import CustomerSubscription
from projectx.modules.legal.models import Contract, Obligation
from projectx.modules.ops.models import Project, Ticket
from projectx.modules.strategy.engine.montecarlo import LEVERS
from projectx.services import Services
from projectx.spine.calendar.models import CalendarEvent, Reminder
from projectx.spine.twin.graph import EFFECTS, ENTITIES, RELATIONS, ontology
from projectx.spine.twin.models import Contact, Deal, Payment, Pipeline
from tests.conftest import new_business

T = "/api/v1/b/{}/twin"
EXTRA_DRIVERS = {"cost_per_lead"}  # measured supporting drivers that aren't levers


def test_the_map_only_names_things_that_exist() -> None:
    import projectx.db.registry  # noqa: F401  (loads every model)

    tables = Base.metadata.tables
    for kind, meta in ENTITIES.items():
        assert meta["table"] in tables, kind
    for a, b, via in RELATIONS:
        assert a in ENTITIES and b in ENTITIES
        table, column = via.split(".")
        assert table == ENTITIES[a]["table"], via  # the arrow starts at the table that holds the link
        assert column in tables[table].columns, via
        assert tables[table].columns[column].foreign_keys, via  # and it really is a foreign key


def test_every_effect_moves_a_real_simulation_driver() -> None:
    for e in EFFECTS:
        assert e["driver"] in set(LEVERS) | EXTRA_DRIVERS, e
        assert e["moves"] in ("revenue", "profit", "churn"), e
        assert e["cause"] and e["effect"]
    assert {e["moves"] for e in EFFECTS} == {"revenue", "profit", "churn"}  # all three numbers are reached
    assert ontology()["entities"][0]["kind"] == "contact"


async def customer_with_everything(services: Services, bid: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    now = utcnow()
    today = date.today()
    async with services.db.tenant(bid) as s:
        pipeline = (await s.execute(select(Pipeline).where(Pipeline.business_id == bid))).scalars().first()
        assert pipeline is not None
        c = Contact(
            business_id=bid,
            stage="customer",
            name="Asha",
            email="asha@example.com",
            company="Asha Co",
            source="referral",
        )
        other = Contact(business_id=bid, stage="lead", name="Someone else", email="x@example.com")
        s.add_all([c, other])
        await s.flush()
        d = Deal(
            business_id=bid,
            pipeline_id=pipeline.id,
            contact_id=c.id,
            title="Brand work",
            stage_key="won",
            status="won",
            value_minor=500_000,
            currency="INR",
            deal_type="one_time",
            won_at=now,
        )
        s.add(d)
        await s.flush()
        s.add(
            Payment(
                business_id=bid,
                contact_id=c.id,
                deal_id=d.id,
                provider="stripe",
                external_id="pi_1",
                amount_minor=200_000,
                currency="INR",
                paid_at=now,
            )
        )
        s.add(
            Invoice(
                business_id=bid,
                number="INV-1",
                contact_id=c.id,
                deal_id=d.id,
                source_key="deal:1",
                currency="INR",
                total_minor=500_000,
                paid_minor=200_000,
                status="partially_paid",
                due_date=today - timedelta(days=5),
            )
        )
        s.add(
            Invoice(
                business_id=bid,
                number="INV-2",
                contact_id=c.id,
                source_key="deal:2",
                currency="INR",
                total_minor=100_000,
                paid_minor=0,
                status="draft",
            )
        )
        s.add(
            Invoice(
                business_id=bid,
                number="INV-3",
                contact_id=other.id,
                source_key="deal:3",
                currency="INR",
                total_minor=900_000,
                paid_minor=0,
                status="sent",
                due_date=today + timedelta(days=3),
            )
        )
        s.add(
            CustomerSubscription(
                business_id=bid,
                contact_id=c.id,
                provider="stripe",
                external_id="sub_1",
                status="active",
                current_period_end=now + timedelta(days=20),
            )
        )
        s.add(Ticket(business_id=bid, contact_id=c.id, subject="Where is my logo?", body="please"))
        s.add(Ticket(business_id=bid, contact_id=c.id, subject="Thanks", body="ok", status="solved"))
        s.add(
            Project(
                business_id=bid,
                deal_id=d.id,
                contact_id=c.id,
                name="Brand book",
                currency="INR",
                started_on=today,
                due_on=today + timedelta(days=10),
            )
        )
        k = Contract(
            business_id=bid,
            kind="customer",
            title="Retainer terms",
            counterparty="Asha Co",
            contact_id=c.id,
            source_key="c1",
            currency="INR",
            status="active",
            end_date=today + timedelta(days=60),
            auto_renews=True,
            notice_days=14,
        )
        s.add(k)
        await s.flush()
        s.add(
            Obligation(
                business_id=bid,
                contract_id=k.id,
                kind="delivery",
                text="Deliver the logo files",
                evidence="clause 4",
                due_date=today + timedelta(days=7),
            )
        )
        s.add(
            CalendarEvent(
                business_id=bid,
                title="Review call",
                starts_at=now + timedelta(days=2),
                ends_at=now + timedelta(days=2, hours=1),
                contact_id=c.id,
            )
        )
        return c.id, other.id


async def test_one_customers_story_joins_every_department(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    cid, other_id = await customer_with_everything(services, bid)
    res = await founder.get(T.format(bid) + f"/customers/{cid}")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["contact"]["name"] == "Asha" and body["contact"]["stage"] == "customer"
    s = body["summary"]
    assert s["received_minor"] == 200_000
    assert s["invoiced_minor"] == 500_000  # the draft is not money anyone owes yet
    assert s["still_owed_minor"] == 300_000 and s["overdue_invoices"] == 1
    assert (s["open_tickets"], s["active_projects"], s["active_contracts"], s["active_subscriptions"]) == (1, 1, 1, 1)
    assert s["next_date"]["what"] == "Deliver the logo files"  # the earliest date still ahead
    assert [d["title"] for d in body["deals"]] == ["Brand work"] and len(body["tickets"]) == 2
    assert body["obligations"][0]["text"] == "Deliver the logo files" and body["meetings"][0]["title"] == "Review call"
    assert {i["number"] for i in body["invoices"]} == {"INV-1", "INV-2"}  # the other customer's invoice is not here
    elsewhere = (await founder.get(T.format(bid) + f"/customers/{other_id}")).json()
    assert elsewhere["summary"]["still_owed_minor"] == 900_000 and elsewhere["deals"] == []


async def test_a_customer_belongs_to_its_own_business(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    other_business = await new_business(founder)
    cid, _ = await customer_with_everything(services, bid)
    assert (await founder.get(T.format(other_business["id"]) + f"/customers/{cid}")).status_code == 404
    assert (await founder.get(T.format(bid) + f"/customers/{uuid.uuid4()}")).status_code == 404


async def test_every_deadline_in_one_list_with_overdue_first(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await customer_with_everything(services, bid)
    today, now = date.today(), datetime.now(UTC)
    async with services.db.tenant(bid) as s:
        s.add(
            Bill(
                business_id=bid,
                supplier="Cloud Co",
                source_key="b1",
                currency="INR",
                amount_minor=40_000,
                due_date=today + timedelta(days=4),
            )
        )
        s.add(
            Bill(
                business_id=bid,
                supplier="Paid Co",
                source_key="b2",
                currency="INR",
                amount_minor=1,
                due_date=today - timedelta(days=9),
                status="paid",
            )
        )
        s.add(
            TaxFiling(
                business_id=bid,
                period_start=today - timedelta(days=90),
                period_end=today - timedelta(days=60),
                due_date=today + timedelta(days=12),
                tax_name="GST",
                currency="INR",
            )
        )
        s.add(
            ComplianceItem(
                business_id=bid,
                rule_key="r",
                title="Annual return",
                area="company",
                kind="filing",
                period="2026",
                due_date=today + timedelta(days=20),
            )
        )
        s.add(Licence(business_id=bid, name="Trade licence", expires_on=today + timedelta(days=25)))
        s.add(Licence(business_id=bid, name="Far licence", expires_on=today + timedelta(days=200)))
        s.add(Reminder(business_id=bid, title="Call the accountant", due_at=now + timedelta(days=1)))
    res = await founder.get(T.format(bid) + "/deadlines?days=30")
    assert res.status_code == 200, res.text
    body = res.json()
    titles = [i["title"] for i in body["items"]]
    assert titles[0] == "Invoice INV-1 is due"  # five days late, still open: first
    assert body["items"][0]["overdue"] is True and body["items"][0]["amount_minor"] == 300_000 and body["overdue"] == 1
    assert (
        "Bill from Paid Co is due" not in titles and "Far licence expires" not in titles
    )  # closed or out of the window
    assert "Last day to give notice on 'Retainer terms'" not in titles  # 46 days away: outside a 30-day window
    for expected in (
        "Bill from Cloud Co is due",
        "GST return is due",
        "Annual return",
        "Trade licence expires",
        "Call the accountant",
        "Review call",
        "Project 'Brand book' is due",
        "Deliver the logo files",
    ):
        assert expected in titles, expected
    assert [i["date"] for i in body["items"]] == sorted(i["date"] for i in body["items"])
    wide = (await founder.get(T.format(bid) + "/deadlines?days=120")).json()
    kinds = {i["kind"] for i in wide["items"]}
    assert {"contract_notice", "contract_ends", "licence_expires"} <= kinds and wide["total"] > body["total"]
    assert (await founder.get(T.format(bid) + "/deadlines?days=0")).status_code == 422


async def test_the_ontology_endpoint_says_what_the_twin_holds(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await customer_with_everything(services, bid)
    body = (await founder.get(T.format(bid) + "/ontology")).json()
    assert len(body["entities"]) == len(ENTITIES) and len(body["relations"]) == len(RELATIONS)
    assert body["holds"]["contact"] == 2 and body["holds"]["invoice"] == 3 and body["holds"]["employee"] == 0
    assert {e["moves"] for e in body["effects"]} == {"revenue", "profit", "churn"}
