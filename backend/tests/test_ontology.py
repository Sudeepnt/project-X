"""The business ontology (mandate step D): the cash loop as one path, object types, and each object's own view."""

from __future__ import annotations

import itertools
import uuid
from datetime import date
from typing import Any

import httpx
from sqlalchemy import select, update

from projectx.modules.finance.models import Invoice
from projectx.modules.gtm.sales import SalesProposal
from projectx.modules.legal.models import Contract
from projectx.modules.ops.delivery import cost_job
from projectx.modules.ops.models import Project, Task
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.cash_loop import tie
from projectx.spine.twin.models import Deal, Payment
from tests.conftest import new_business, sign_up


def url(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


async def _deal(founder: Any, business: dict[str, Any], value: int = 120_000) -> tuple[dict[str, Any], dict[str, Any]]:
    pipelines = (await founder.get(url(business, "/gtm/pipelines"))).json()["items"]
    advertisers = next(p for p in pipelines if p["key"] == "advertisers")
    contact = (
        await founder.post(
            url(business, "/gtm/contacts"),
            json={"email": f"loop-{uuid.uuid4().hex[:6]}@example.com", "name": "Loop Client", "stage": "lead"},
        )
    ).json()
    deal = (
        await founder.post(
            url(business, "/gtm/deals"),
            json={
                "pipeline_id": advertisers["id"],
                "title": "Brand refresh",
                "contact_id": contact["id"],
                "value_minor": value,
            },
        )
    ).json()
    return contact, deal


async def _approve(founder: Any, services: Services, bid: uuid.UUID, action_type: str) -> None:
    async with services.db.tenant(bid) as s:
        card = (
            await s.execute(select(Decision).where(Decision.action_type == action_type, Decision.status == "pending"))
        ).scalar_one()
    assert (await founder.post(f"/api/v1/b/{bid}/decisions/{card.id}/approve", json={})).status_code == 200
    await Worker(services).run_until_idle()


# ---------------------------------------------------------------- the cash loop as one path


async def _full_loop(services: Services, founder: Any, business: dict[str, Any]) -> dict[str, uuid.UUID]:
    """A deal taken from proposal to paid invoice through the API and the bus. Returns each object's id."""
    bid = uuid.UUID(business["id"])
    contact, deal = await _deal(founder, business)
    written = await founder.post(
        url(business, f"/gtm/sales/deals/{deal['id']}/proposal"),
        json={"lines": [{"description": "Brand refresh", "unit_minor": 120_000}]},
    )
    assert written.status_code == 201, written.text
    await founder.patch(url(business, f"/gtm/deals/{deal['id']}"), json={"stage_key": "advertiser"})
    await Worker(services).run_until_idle()  # Legal drafts the contract, Delivery opens the project, Finance invoices
    await _approve(founder, services, bid, "finance.send_invoice")

    from projectx.modules.gtm.crm.payments import record_payment

    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        invoice = (await s.execute(select(Invoice).where(Invoice.deal_id == uuid.UUID(deal["id"])))).scalar_one()
        await record_payment(
            s,
            biz,
            provider="stripe",
            external_id=f"pi_{uuid.uuid4().hex[:8]}",
            amount_minor=invoice.total_minor,
            currency=invoice.currency,
            contact_id=uuid.UUID(contact["id"]),
        )
    await Worker(services).run_until_idle()  # Finance matches the money to the invoice

    deal_id = uuid.UUID(deal["id"])
    async with services.db.tenant(bid) as s:
        proposal = (await s.execute(select(SalesProposal).where(SalesProposal.deal_id == deal_id))).scalar_one()
        contract = (await s.execute(select(Contract).where(Contract.deal_id == deal_id))).scalar_one()
        project = (await s.execute(select(Project).where(Project.deal_id == deal_id))).scalar_one()
        invoice = (await s.execute(select(Invoice).where(Invoice.deal_id == deal_id))).scalar_one()
        payment = (await s.execute(select(Payment).where(Payment.contact_id == uuid.UUID(contact["id"])))).scalar_one()
    assert proposal.id == uuid.UUID(written.json()["id"])
    return {
        "client": uuid.UUID(contact["id"]),
        "deal": deal_id,
        "proposal": proposal.id,
        "contract": contract.id,
        "project": project.id,
        "invoice": invoice.id,
        "payment": payment.id,
    }


async def test_the_cash_loop_is_one_path(services: Services, founder: Any, business: dict[str, Any]) -> None:
    """Client → Deal → Proposal → Contract → Project → Invoice → Payment: each object records the one before it,
    though four departments make them in their own jobs, in no fixed order."""
    ids = await _full_loop(services, founder, business)
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        deal = await s.get(Deal, ids["deal"])
        proposal = await s.get(SalesProposal, ids["proposal"])
        contract = await s.get(Contract, ids["contract"])
        project = await s.get(Project, ids["project"])
        invoice = await s.get(Invoice, ids["invoice"])
        payment = await s.get(Payment, ids["payment"])
    assert deal and proposal and contract and project and invoice and payment
    assert deal.contact_id == ids["client"]  # client → deal
    assert proposal.deal_id == ids["deal"]  # deal → proposal
    assert contract.proposal_id == ids["proposal"]  # proposal → contract
    assert project.contract_id == ids["contract"]  # contract → project
    assert invoice.project_id == ids["project"]  # project → invoice
    assert invoice.status == "paid" and payment.invoice_id == ids["invoice"]  # invoice → payment


async def test_links_are_tied_whatever_order_the_parts_are_made_in(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    """Invoice first, then project, then contract, then proposal: the last one made fills every link, and a link
    someone set by hand is kept."""
    bid = uuid.UUID(business["id"])
    _, deal = await _deal(founder, business)
    deal_id = uuid.UUID(deal["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        d = await s.get(Deal, deal_id)
        assert biz is not None and d is not None
        from projectx.modules.finance.service import create_invoice
        from projectx.modules.legal.service import draft_contract
        from projectx.modules.ops.service import start_project

        inv, _ = await create_invoice(
            s, biz, source_key=f"t:{deal_id}", lines=[{"description": "Work", "unit_minor": 1_000}], deal_id=deal_id
        )
        assert inv.project_id is None  # nothing to tie to yet
        project = await start_project(s, biz, d, cause={})
        assert inv.project_id == project.id and project.contract_id is None
        contract, _ = await draft_contract(
            s, biz, kind="customer", title="Agreement", counterparty="Loop Client", source_key=f"t:{deal_id}",
            body="Terms", deal_id=deal_id,
        )  # fmt: skip
        assert project.contract_id == contract.id and contract.proposal_id is None
        await s.flush()

    written = await founder.post(
        url(business, f"/gtm/sales/deals/{deal['id']}/proposal"),
        json={"lines": [{"description": "Brand refresh", "unit_minor": 120_000}]},
    )
    async with services.db.tenant(bid) as s:
        contract2 = await s.get(Contract, contract.id)
        assert contract2 is not None and contract2.proposal_id == uuid.UUID(written.json()["id"])

        # A link set by hand stays.
        other = Project(business_id=bid, name="Other", currency="INR", started_on=date.today())
        s.add(other)
        await s.flush()
        await s.execute(update(Invoice).where(Invoice.id == inv.id).values(project_id=other.id))
        await tie(s, deal_id)
        assert (await s.get(Invoice, inv.id, populate_existing=True)).project_id == other.id  # type: ignore[union-attr]


async def test_milestone_invoices_name_their_project_and_count_in_its_margin(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    _, deal = await _deal(founder, business, value=100_000)
    async with services.db.tenant(bid) as s:
        await s.execute(
            update(Deal).where(Deal.id == uuid.UUID(deal["id"])).values(attributes={"billing": "milestones"})
        )
    await founder.patch(url(business, f"/gtm/deals/{deal['id']}"), json={"stage_key": "advertiser"})
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        tasks = (await s.execute(select(Task).where(Task.milestone.is_(True)).order_by(Task.position))).scalars().all()
    res = await founder.post(url(business, f"/ops/tasks/{tasks[0].id}/done"))
    assert res.status_code == 200
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        project = (await s.execute(select(Project).where(Project.deal_id == uuid.UUID(deal["id"])))).scalar_one()
        invoice = (await s.execute(select(Invoice).where(Invoice.source_key.startswith("milestone:")))).scalar_one()
        assert invoice.project_id == project.id and invoice.deal_id == project.deal_id
        assert biz is not None
        margin = await cost_job(s, biz, project)
    assert margin.revenue_minor == invoice.subtotal_minor == 50_000  # milestone revenue used to be left out


# ---------------------------------------------------------------- object types and the maps


def test_every_action_and_pack_maps_to_objects_that_exist() -> None:
    """How "every new pack must map to existing objects before any agent is built for it" is enforced."""
    from projectx.spine.modules import load_modules
    from projectx.spine.packs.registry import PACKS
    from projectx.spine.policy.actions import all_actions
    from projectx.spine.twin import objects as o

    load_modules()
    actions = [a for a in all_actions() if not a.key.startswith("test.")]  # other tests register their own
    assert {a.key for a in actions} == set(o.ACTION_KIND), "every registered action acts on one kind"
    assert set(PACKS) == set(o.PACK_KINDS), "every pack names the kinds it works on"
    named = (
        set(o.ACTION_KIND.values()) | {k for kinds in o.PACK_KINDS.values() for k in kinds} | set(o.DECLARED.values())
    )
    assert named <= set(o.BY_KIND), named - set(o.BY_KIND)
    for a in actions:
        assert a.pack in PACKS, f"{a.key}: its pack {a.pack} is not registered"
        assert o.ACTION_KIND[a.key] in o.PACK_KINDS[a.pack], (a.key, a.pack)
    worked_on = {k for kinds in o.PACK_KINDS.values() for k in kinds}
    assert set(o.BY_KIND) - worked_on == {"decision"}  # the record every pack leaves, not something one works on
    for t in o.TYPES:
        assert t.models and t.title and t.what, t.kind
        for path in t.models:
            assert o.key_columns(path), path  # each object can be named by one key
    assert len({t.kind for t in o.TYPES}) == len(o.TYPES)


def test_the_cash_loop_and_the_eight_it_links_to_are_in_the_graph() -> None:
    from projectx.db.base import Base
    from projectx.spine.twin import objects as o
    from projectx.spine.twin.cash_loop import PATH
    from projectx.spine.twin.object_view import STEP_VIA

    assert PATH == ("client", "deal", "proposal", "contract", "project", "invoice", "payment")
    assert [t.kind for t in o.TYPES if t.on_cash_loop] == list(PATH)
    for kind in ("person", "vendor", "employee", "expense", "document", "task", "decision", "rule"):
        assert kind in o.BY_KIND
    arrows = {(x.source, x.column, x.to) for x in o.links()}
    for before, after in itertools.pairwise(PATH):
        assert (after, STEP_VIA[after], before) in arrows, (after, before)  # each step records the one before it

    tables = Base.metadata.tables
    for where, kind in o.DECLARED.items():
        table, column = where.split(".")
        assert column in tables[table].columns, where
        assert not tables[table].columns[column].foreign_keys, f"{where} has a foreign key: no need to declare it"
        assert kind in o.BY_KIND


def test_properties_mark_money_dates_status_and_links_and_hide_keys_and_secrets() -> None:
    from projectx.spine.twin import objects as o

    invoice = {p["name"]: p for p in o.properties(o.BY_KIND["invoice"].models[0])}
    assert "id" not in invoice and "business_id" not in invoice
    assert invoice["total_minor"] == {"name": "total_minor", "type": "money", "currency": "currency"}
    assert invoice["due_date"]["type"] == "date" and invoice["created_at"]["type"] == "datetime"
    assert invoice["status"]["type"] == "status"
    assert invoice["project_id"] == {"name": "project_id", "type": "link", "to": "project"}
    assert invoice["contact_id"]["to"] == "client"  # a contact on the money side is a client

    accounts = {p["name"] for p in o.properties(o.BY_KIND["channel_account"].models[0])}
    assert "secret_id" not in accounts
    outreach = {p["name"]: p for p in o.properties(o.BY_KIND["outreach"].models[0])}
    assert outreach["contact_id"]["to"] == "person"  # a prospect is a person until they buy


# ---------------------------------------------------------------- one object, whole


async def test_one_object_whole(services: Services, founder: Any, business: dict[str, Any]) -> None:
    ids = await _full_loop(services, founder, business)
    twin = url(business, "/twin/objects")

    res = await founder.get(f"{twin}/invoice/{ids['invoice']}")
    assert res.status_code == 200, res.text
    inv = res.json()
    assert (inv["kind"], inv["type"], inv["department"], inv["id"]) == (
        "invoice",
        "Invoice",
        "finance",
        str(ids["invoice"]),
    )
    props = {p["name"]: p for p in inv["properties"]}
    assert props["status"]["value"] == "paid" and props["total_minor"]["currency"] == props["currency"]["value"]
    out = {x["via"]: x for x in inv["links"]["out"]}
    assert out["project_id"]["id"] == str(ids["project"]) and out["project_id"]["name"] == "Brand refresh"
    assert out["contact_id"]["kind"] == "client" and out["deal_id"]["kind"] == "deal"
    assert inv["cash_loop"]["step"] == 6 and inv["cash_loop"]["before"]["id"] == str(ids["project"])
    assert [x["id"] for x in inv["cash_loop"]["after"]] == [str(ids["payment"])]
    assert inv["cash_loop"]["after"][0]["name"].startswith("Payment of ")  # nameless objects go by their amount
    sending = next(a for a in inv["actions"] if a["key"] == "finance.send_invoice")
    assert sending["level"]["slug"] == "ask_first" and sending["recent"][0]["status"] in ("executed", "approved")
    assert {a["key"] for a in inv["actions"]} == {
        "finance.send_invoice",
        "finance.send_reminder",
        "legal.send_demand_letter",
    }
    billing = next(p for p in inv["owner_and_rules"] if p["pack"] == "finance.billing")
    assert billing["by"] == "agent" and billing["actions"] == ["finance.send_invoice"]
    assert billing["steps"]["by"] == "built in" and billing["steps"]["steps"]
    assert billing["gate"]["agreed"] is False and billing["gate"]["approval"]
    events = [e["type"] for e in inv["trace"]["events"]]
    assert "finance.invoice.created" in events and "finance.invoice.paid" in events
    assert any(d["action"] == "finance.send_invoice" for d in inv["trace"]["decisions"])

    # Each step of the loop shows the one before it and the ones after it.
    for kind, before, after in (
        ("deal", "client", "proposal"),
        ("proposal", "deal", "contract"),
        ("contract", "proposal", "project"),
        ("project", "contract", "invoice"),
        ("payment", "invoice", None),
    ):
        view = (await founder.get(f"{twin}/{kind}/{ids[kind]}")).json()
        assert view["cash_loop"]["before"]["id"] == str(ids[before]), kind
        assert [x["id"] for x in view["cash_loop"]["after"]] == ([str(ids[after])] if after else []), kind
    client = (await founder.get(f"{twin}/client/{ids['client']}")).json()
    assert client["cash_loop"]["before"] is None and [x["id"] for x in client["cash_loop"]["after"]] == [
        str(ids["deal"])
    ]
    linked = {g["via"] for g in client["links"]["in"]}
    assert {"deals.contact_id", "fin_invoices.contact_id", "payments.contact_id"} <= linked

    # The older map's names open here too; what doesn't exist is a 404, and another business sees nothing.
    assert (await founder.get(f"{twin}/contact/{ids['client']}")).json()["kind"] == "person"
    assert (await founder.get(f"{twin}/spaceship/{ids['client']}")).status_code == 404
    assert (await founder.get(f"{twin}/invoice/{uuid.uuid4()}")).status_code == 404
    assert (await founder.get(f"{twin}/invoice/not-an-id")).status_code == 404
    other = (await founder.post("/api/v1/businesses", json={"name": "Elsewhere", "country": "IN"})).json()
    assert (await founder.get(url(other, f"/twin/objects/invoice/{ids['invoice']}"))).status_code == 404

    types = (await founder.get(twin)).json()
    assert types["cash_loop"][0] == "client" and len(types["types"]) > 100
    assert (await founder.get(url(business, "/twin/ontology"))).json()["objects"][0]["kind"] == "client"


async def test_owner_and_rules_follow_the_activation_contract(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    ids = await _full_loop(services, founder, business)
    agreed = await founder.post(url(business, "/activation/agree"), json={"packs": [{"pack": "finance.billing"}]})
    assert agreed.status_code in (200, 201), agreed.text
    inv = (await founder.get(url(business, f"/twin/objects/invoice/{ids['invoice']}"))).json()
    packs = {p["pack"]: p for p in inv["owner_and_rules"]}
    assert packs["finance.billing"]["gate"]["agreed"] is True and packs["finance.billing"]["gate"]["mode"] == "shadow"
    assert packs["finance.billing"]["by"] == "person"  # in shadow a person still does the real work
    assert packs["finance.collections"]["gate"] == {"agreed": True, "mode": "off"}  # not named: switched off
    rule = await founder.get(url(business, "/twin/objects/rule/finance.billing"))
    assert rule.status_code == 200 and rule.json()["name"] == "finance.billing" and rule.json()["trace"] is None


async def test_the_map_keeps_what_the_departments_own_pages_keep(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    """An introduction is shared by the three businesses it names and nobody else; a card that says what somebody is
    paid is for the owner and admins; and so is who has access to what."""
    from projectx.modules.network.referrals import VillageReferral
    from projectx.spine.tenancy.models import Membership

    others = [uuid.UUID((await new_business(founder))["id"]) for _ in range(3)]
    bid = uuid.UUID(business["id"])
    async with services.db.session() as s:
        intro = VillageReferral(
            referrer_business_id=others[0], to_business_id=others[1], introduced_business_id=others[2], note="private"
        )
        s.add(intro)
        await s.flush()
        intro_id = intro.id
    assert (await founder.get(url(business, "/twin/objects/referral"))).json()["items"] == []
    assert (await founder.get(url(business, f"/twin/objects/referral/{intro_id}"))).status_code == 404
    named = (await founder.get(f"/api/v1/b/{others[1]}/twin/objects/referral")).json()["items"]
    assert [x["id"] for x in named] == [str(intro_id)]

    async with services.db.tenant(bid) as s:
        offer = Decision(business_id=bid, action_type="people.send_offer", kind="approval", level=1,
                         title="Offer Ira 77,700 a month", payload={}, requested_by="test")  # fmt: skip
        s.add(offer)
        await s.flush()
        offer_id = offer.id
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as other:
        editor = await sign_up(other)
        async with services.db.session() as s:
            s.add(Membership(user_id=uuid.UUID(editor.user["id"]), business_id=bid, role="editor"))
        for who, sees in ((founder, [str(offer_id)]), (editor, [])):
            cards = (await who.get(url(business, "/twin/objects/decision"))).json()["items"]
            assert [c["id"] for c in cards] == sees
            counted = {k["kind"]: k["count"] for k in (await who.get(url(business, "/twin/kinds"))).json()["items"]}
            assert counted["decision"] == len(sees)
        assert (await editor.get(url(business, f"/twin/objects/decision/{offer_id}"))).status_code == 404
        assert (await editor.get(url(business, "/twin/objects/access"))).status_code == 403
