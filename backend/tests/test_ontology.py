"""The business ontology (mandate step D): the cash loop as one path, object types, and each object's own view."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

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


async def test_the_cash_loop_is_one_path(services: Services, founder: Any, business: dict[str, Any]) -> None:
    """Client → Deal → Proposal → Contract → Project → Invoice → Payment: each object records the one before it,
    though four departments make them in their own jobs, in no fixed order."""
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

    async with services.db.tenant(bid) as s:
        d = await s.get(Deal, uuid.UUID(deal["id"]))
        proposal = (await s.execute(select(SalesProposal).where(SalesProposal.deal_id == d.id))).scalar_one()  # type: ignore[union-attr]
        contract = (await s.execute(select(Contract).where(Contract.deal_id == d.id))).scalar_one()  # type: ignore[union-attr]
        project = (await s.execute(select(Project).where(Project.deal_id == d.id))).scalar_one()  # type: ignore[union-attr]
        invoice = (await s.execute(select(Invoice).where(Invoice.deal_id == d.id))).scalar_one()  # type: ignore[union-attr]
        payment = (await s.execute(select(Payment).where(Payment.contact_id == uuid.UUID(contact["id"])))).scalar_one()
    assert d is not None and str(d.contact_id) == contact["id"]  # client → deal
    assert proposal.id == uuid.UUID(written.json()["id"])  # deal → proposal
    assert contract.proposal_id == proposal.id  # proposal → contract
    assert project.contract_id == contract.id  # contract → project
    assert invoice.project_id == project.id  # project → invoice
    assert invoice.status == "paid" and payment.invoice_id == invoice.id  # invoice → payment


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
