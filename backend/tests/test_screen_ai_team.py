"""What the "AI team" and "whole business" screens lean on: how a department's work turned out and the last things it
did, one department's skills on their own, what each piece of recorded work was about, long lists that come in pages,
and a business that can be walked: how many of each kind of thing there are, one kind as a list that can be searched,
plain names for everything, and nothing opened here that the department's own screen keeps for admins."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import update

from projectx.kernel.time import utcnow
from projectx.modules.finance.models import Bill, Invoice
from projectx.modules.people.models import Employee
from projectx.services import Services
from projectx.spine.activation.models import PackCase
from projectx.spine.decisions.models import Decision
from projectx.spine.gateway.models import ModelCall
from projectx.spine.tenancy.models import Business, Membership
from projectx.spine.twin.models import Contact
from tests.conftest import new_business
from tests.test_blueprint_gaps import b


async def _decision(services: Services, bid: uuid.UUID, action: str, status: str, **more: Any) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        row = Decision(
            **{
                "business_id": bid,
                "action_type": action,
                "kind": "approval",
                "status": status,
                "level": 2,
                "title": f"{action} {status}",
                "requested_by": "agent",
                **more,
            }
        )
        s.add(row)
        await s.flush()
        return row.id


async def _role(services: Services, bid: uuid.UUID, role: str) -> None:
    async with services.db.session() as s:
        await s.execute(update(Membership).where(Membership.business_id == bid).values(role=role))


async def test_a_department_says_how_its_work_turned_out_and_the_last_things_it_did(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    now = utcnow()
    await _decision(services, bid, "finance.send_invoice", "executed", executed_at=now - timedelta(hours=2))
    await _decision(services, bid, "finance.send_invoice", "executed", edited=True, executed_at=now)
    await _decision(services, bid, "finance.send_reminder", "rejected", decided_at=now - timedelta(hours=1))
    await _decision(services, bid, "finance.pay_bill", "failed", decided_at=now - timedelta(hours=3))
    await _decision(services, bid, "finance.send_invoice", "pending")
    await _decision(services, bid, "finance.send_invoice", "executed", kind="promotion")  # not a piece of work
    old = await _decision(services, bid, "finance.send_invoice", "executed", executed_at=now - timedelta(days=60))
    async with services.db.tenant(bid) as s:
        row = await s.get(Decision, old)
        assert row is not None
        row.created_at = now - timedelta(days=60)
    # Office work and customer success answer to the lead whose skill it is, not to the first word of the key.
    await _decision(services, bid, "admin.approve_purchase", "pending")
    await _decision(services, bid, "success.save_customer", "executed", executed_at=now)

    team = {i["module"]: i for i in (await founder.get(b(business, "/executives"))).json()["items"]}
    assert team["finance"]["work"] == {"done": 2, "changed": 1, "turned_down": 1, "undone": 0, "failed": 1}
    assert team["ops"]["work"]["done"] == 1 and team["people"]["work"]["done"] == 0
    assert team["finance"]["name"] == "Money"
    assert team["legal"]["decisions_waiting"]["count"] == 1

    finance = (await founder.get(b(business, "/executives/finance"))).json()
    assert finance["work"] == team["finance"]["work"] and finance["work_days"] == 30
    titles = [r["title"] for r in finance["recent"]]
    assert titles[0] == "finance.send_invoice executed" and "finance.send_invoice pending" not in titles
    assert finance["recent"][0]["changed"] is True and len(titles) == 5
    assert (await founder.get(b(business, "/executives/nothing"))).status_code == 404


async def test_one_departments_skills_come_on_their_own(founder: Any, business: dict[str, Any]) -> None:
    items = (await founder.get(b(business, "/packs?module=network"))).json()["items"]
    assert items and {i["module"] for i in items} == {"network"}
    assert len((await founder.get(b(business, "/packs"))).json()["items"]) > len(items)


async def test_recorded_work_says_what_it_was_about_and_comes_in_pages(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    now = utcnow()
    chains = [uuid.uuid4() for _ in range(5)]
    async with services.db.tenant(bid) as s:
        for n, chain in enumerate(chains):
            for task in ("ops.triage", "ops.answer"):
                s.add(
                    ModelCall(
                        business_id=bid,
                        correlation_id=chain,
                        task=task,
                        rung="small",
                        provider="fake",
                        model="m",
                        status="ok",
                        request_hash=uuid.uuid4().hex,
                        created_at=now - timedelta(minutes=n // 2),  # two share a moment: the page must not lose one
                    )
                )
    card = await _decision(services, bid, "ops.reply_ticket", "pending", title="Reply to Ann", correlation_id=chains[0])
    seen: list[str] = []
    path = "/traces?limit=2"
    while path:
        page = (await founder.get(b(business, path))).json()
        assert all(i["work"] == ["ops.answer", "ops.triage"] for i in page["items"])
        seen += [i["trace_id"] for i in page["items"]]
        path = f"/traces?limit=2&cursor={page['next_cursor']}" if page["next_cursor"] else ""
    assert sorted(seen) == sorted(str(c) for c in chains)
    steps = (await founder.get(b(business, f"/traces/{chains[0]}"))).json()["steps"]
    assert next(s for s in steps if s["id"] == str(card))["title"] == "Reply to Ann"


async def test_corrections_and_trial_work_come_in_pages(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    for _ in range(3):
        d = await _decision(services, bid, "finance.send_invoice", "done", kind="shadow")
        async with services.db.tenant(bid) as s:
            s.add(
                PackCase(
                    business_id=bid,
                    pack="finance.billing",
                    action_type="finance.send_invoice",
                    source="rejected",
                    decision_id=d,
                )
            )
    for path in ("/activation/cases", "/activation/shadow"):
        first = (await founder.get(b(business, f"{path}?limit=2"))).json()
        rest = (await founder.get(b(business, f"{path}?limit=2&cursor={first['next_cursor']}"))).json()
        assert len({i["id"] for i in (*first["items"], *rest["items"])}) == 3 and rest["next_cursor"] is None
    await founder.post(b(business, "/activation/agree"), json={"packs": [{"pack": "finance.billing"}]})
    await founder.patch(b(business, "/activation/packs/finance.billing"), json={"after_hours": 5})
    first = (await founder.get(b(business, "/activation/versions?limit=1"))).json()
    rest = (await founder.get(b(business, f"/activation/versions?limit=1&cursor={first['next_cursor']}"))).json()
    assert [first["items"][0]["version"], rest["items"][0]["version"]] == [2, 1] and rest["next_cursor"] is None


async def _things(services: Services, business: dict[str, Any]) -> dict[str, uuid.UUID]:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        buyer = Contact(business_id=bid, name="Oakline Cafe", email="hello@oakline.example", stage="lead")
        reader = Contact(business_id=bid, email="reader@pine.example", stage="subscriber")
        s.add_all([buyer, reader])
        await s.flush()
        invoices = [
            Invoice(
                business_id=bid,
                contact_id=buyer.id,
                number=f"T-{n}",
                source_key=f"t{n}",
                currency=biz.currency,
                total_minor=1000 + n,
                status="sent",
            )
            for n in range(3)
        ]
        bill = Bill(
            business_id=bid,
            supplier="Fernbrook Mills",
            category="other",
            source_key="b1",
            currency=biz.currency,
            amount_minor=500,
            due_date=date.today(),
        )
        person = Employee(
            business_id=bid,
            name="Ravi",
            email="ravi@team.example",
            role="Baker",
            start_date=date(2026, 1, 1),
            currency=biz.currency,
            monthly_salary_minor=9_000_00,
        )
        s.add_all([*invoices, bill, person])
        await s.flush()
        return {"buyer": buyer.id, "reader": reader.id, "bill": bill.id, "person": person.id}


async def test_every_kind_is_counted_and_one_kind_is_a_list_that_can_be_searched(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    ids = await _things(services, business)
    kinds = {k["kind"]: k for k in (await founder.get(b(business, "/twin/kinds"))).json()["items"]}
    assert kinds["invoice"]["count"] == 3 and kinds["employee"]["count"] == 1 and kinds["deal"]["count"] == 0
    assert (kinds["client"]["count"], kinds["person"]["count"]) == (1, 2)  # someone who only reads isn't a customer

    first = (await founder.get(b(business, "/twin/objects/invoice?limit=2"))).json()
    rest = (await founder.get(b(business, f"/twin/objects/invoice?limit=2&cursor={first['next_cursor']}"))).json()
    both = {i["name"]: i for i in (*first["items"], *rest["items"])}
    assert sorted(both) == ["T-0", "T-1", "T-2"] and len(first["items"]) == 2
    assert both["T-2"]["amount_minor"] == 1002 and both["T-2"]["status"] == "sent"
    assert rest["next_cursor"] is None

    clients = (await founder.get(b(business, "/twin/objects/client?q=OAKLINE"))).json()["items"]
    assert [c["id"] for c in clients] == [str(ids["buyer"])] and clients[0]["stage"] == "lead"
    assert (await founder.get(b(business, "/twin/objects/client?q=100%"))).json()["items"] == []
    people = (await founder.get(b(business, "/twin/objects/person?q=pine"))).json()["items"]
    assert people[0]["name"] == "reader@pine.example"  # nobody is called by a piece of an id
    bills = (await founder.get(b(business, "/twin/objects/expense"))).json()["items"]
    assert bills[0]["name"] == "Fernbrook Mills"
    assert (await founder.get(b(business, "/twin/objects/spaceship"))).status_code == 404

    # One customer's invoices, page by page, and nobody else's.
    for who, count in ((ids["buyer"], 3), (ids["reader"], 0)):
        theirs = f"/twin/objects/invoice?of_kind=client&of_id={who}"
        assert len((await founder.get(b(business, theirs))).json()["items"]) == count
    assert (await founder.get(b(business, theirs.replace("client", "spaceship")))).status_code == 404

    # Rules are named by the skill they are for, not by an id: they come whole.
    await founder.post(b(business, "/activation/agree"), json={"packs": [{"pack": "finance.billing"}]})
    rules = (await founder.get(b(business, "/twin/objects/rule?limit=1"))).json()["items"]
    assert "finance.billing" in [r["id"] for r in rules]


async def test_every_kind_can_be_listed_and_searched(founder: Any, business: dict[str, Any]) -> None:
    for kind in (await founder.get(b(business, "/twin/kinds"))).json()["items"]:
        for query in ("", "?q=zzz"):
            res = await founder.get(b(business, f"/twin/objects/{kind['kind']}{query}"))
            assert res.status_code == 200, (kind["kind"], res.text)


async def test_another_business_sees_none_of_it(services: Services, founder: Any, business: dict[str, Any]) -> None:
    await _things(services, business)
    other = await new_business(founder, name="Elsewhere")
    assert (await founder.get(b(other, "/twin/objects/invoice"))).json()["items"] == []
    counts = {k["kind"]: k["count"] for k in (await founder.get(b(other, "/twin/kinds"))).json()["items"]}
    assert counts["invoice"] == counts["client"] == counts["employee"] == 0


async def test_pay_and_people_stay_with_admins_here_as_on_their_own_screen(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    ids = await _things(services, business)
    bid = uuid.UUID(business["id"])
    employee = b(business, f"/twin/objects/employee/{ids['person']}")
    assert (await founder.get(employee)).status_code == 200
    await _role(services, bid, "viewer")
    assert (await founder.get(b(business, "/people/employees"))).status_code == 403
    assert (await founder.get(employee)).status_code == 403
    assert (await founder.get(b(business, "/twin/objects/employee"))).status_code == 403
    kinds = {k["kind"] for k in (await founder.get(b(business, "/twin/kinds"))).json()["items"]}
    assert "invoice" in kinds and not kinds & {"employee", "payroll_run", "candidate", "performance_review"}
    assert (await founder.get(b(business, "/twin/objects/invoice"))).status_code == 200


async def test_an_editor_never_reads_what_the_team_is_paid(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    ids = await _things(services, business)
    bid = uuid.UUID(business["id"])
    offer = await _decision(
        services, bid, "people.send_offer", "pending", payload={"role": "Baker", "monthly_salary_minor": 7_654_321}
    )
    pages = [
        "/executives",
        "/executives/people",
        "/executives/finance",
        "/twin/kinds",
        "/twin/objects/invoice",
        "/twin/objects/decision",
        f"/twin/objects/client/{ids['buyer']}",
        f"/twin/customers/{ids['buyer']}",
    ]
    card = b(business, f"/twin/objects/decision/{offer}")
    employee = b(business, f"/twin/objects/employee/{ids['person']}")
    assert "7654321" in (await founder.get(card)).text and "900000" in (await founder.get(employee)).text
    assert "monthly_payroll_minor" in (await founder.get(b(business, "/executives/people"))).json()["numbers"]
    await _role(services, bid, "editor")
    for page in pages:
        res = await founder.get(b(business, page))
        assert res.status_code == 200, (page, res.text)
        assert "payroll_minor" not in res.text and "salary" not in res.text, page
        assert "7654321" not in res.text and "900000" not in res.text and "9,000.00" not in res.text, page
    assert (await founder.get(card)).status_code == 404  # not theirs to see at all, as on the Decisions page
    assert (await founder.get(employee)).status_code == 403
    assert (await founder.get(b(business, "/twin/objects/employee"))).status_code == 403


async def test_everything_has_a_plain_name(founder: Any, business: dict[str, Any]) -> None:
    words = (await founder.get(b(business, "/twin/words"))).json()
    assert words["kinds"]["ip_asset"] == "Trademark or IP"
    assert words["skills"]["finance.collections"] == "Payment reminders"
    assert words["skill_departments"]["admin.travel"] == "legal"
    assert words["events"]["finance.invoice.paid"] and words["actions"]["finance.send_invoice"]
    assert all(v.strip() for part in words.values() for v in part.values())


async def test_dates_say_when_there_are_more_than_are_shown(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    for n in range(3):
        when = (utcnow() + timedelta(days=2 + n)).isoformat()
        made = await founder.post(b(business, "/reminders"), json={"title": f"Call {n}", "due_at": when})
        assert made.status_code in (200, 201), made.text
    out = (await founder.get(b(business, "/twin/deadlines?days=30&limit=2"))).json()
    assert len(out["items"]) == 2 and out["total"] == 3
