"""Customer success: health from the records with churn alerts and saves, renewal quotes that renew the contract or
count as lost, customer onboarding that ticks from delivery, and help-article gaps closed by an article."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from projectx.kernel.time import today_in, utcnow
from projectx.modules.finance.models import Invoice
from projectx.modules.legal.models import Contract
from projectx.modules.ops import success
from projectx.modules.ops.models import Article, Ticket
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact
from tests.test_blueprint_gaps import b
from tests.test_finance import _won_deal


async def _customer(services: Services, bid: uuid.UUID) -> tuple[uuid.UUID, Business]:
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        c = Contact(
            business_id=bid, name="Delta Foods", email=f"ops-{uuid.uuid4().hex[:4]}@delta.example", stage="lead"
        )
        s.add(c)
        await s.flush()
        return c.id, biz


async def test_health_falls_to_red_opens_a_save_task_and_recovery_counts_as_saved(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    cid, biz = await _customer(services, bid)
    today = today_in(biz.timezone)
    async with services.db.tenant(bid) as s:
        s.add(
            Invoice(
                business_id=bid,
                number="INV-9001",
                source_key="t:1",
                contact_id=cid,
                currency=biz.currency,
                total_minor=50_000,
                subtotal_minor=50_000,
                status="overdue",
                issue_date=today - timedelta(days=60),
                due_date=today - timedelta(days=45),
            )
        )
        for i in range(3):
            s.add(
                Ticket(
                    business_id=bid,
                    contact_id=cid,
                    subject=f"Broken {i}",
                    body="x",
                    sentiment="negative",
                    kind="problem",
                    csat=1,
                )
            )
    await success.daily(services, bid)
    rows = (await founder.get(b(business, "/success/health"))).json()["items"]
    me = next(r for r in rows if r["contact_id"] == str(cid))
    assert me["band"] == "red" and me["alert_open"] and len(me["reasons"]) >= 3
    async with services.db.tenant(bid) as s:
        card = await s.scalar(select(Decision).where(Decision.action_type == "success.save_customer"))
        assert card is not None and "unpaid invoice" in card.summary
    await success.daily(services, bid)  # no second alert while one is open
    async with services.db.tenant(bid) as s:
        cards = (await s.execute(select(Decision).where(Decision.action_type == "success.save_customer"))).all()
        assert len(cards) == 1
        await s.execute(update(Invoice).where(Invoice.number == "INV-9001").values(status="paid", paid_minor=50_000))
        await s.execute(
            update(Ticket).where(Ticket.contact_id == cid).values(sentiment="positive", kind="question", csat=5)
        )
    await success.daily(services, bid)
    me = next(
        r for r in (await founder.get(b(business, "/success/health"))).json()["items"] if r["contact_id"] == str(cid)
    )
    assert me["band"] == "green" and not me["alert_open"]
    async with services.db.tenant(bid) as s:
        from projectx.spine.ledger.models import LedgerEvent

        saved = await s.scalar(select(LedgerEvent.id).where(LedgerEvent.type == "success.customer.saved"))
        assert saved is not None


async def test_renewals_quote_and_renew_or_lose(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    cid, biz = await _customer(services, bid)
    today = today_in(biz.timezone)
    async with services.db.tenant(bid) as s:
        for title in ("Retainer A", "Retainer B"):
            s.add(
                Contract(
                    business_id=bid,
                    kind="customer",
                    title=title,
                    counterparty="Delta Foods",
                    contact_id=cid,
                    source_key=f"t:{title}",
                    value_minor=120_000,
                    currency=biz.currency,
                    status="active",
                    start_date=today - timedelta(days=345),
                    end_date=today + timedelta(days=20),
                )
            )
    await success.daily(services, bid)
    rens = (await founder.get(b(business, "/success/renewals"))).json()["items"]
    assert len(rens) == 2 and all(r["quote_id"] for r in rens)
    await success.daily(services, bid)
    assert len((await founder.get(b(business, "/success/renewals"))).json()["items"]) == 2  # once per term

    async with services.db.tenant(bid) as s:
        sends = list(
            (await s.execute(select(Decision.id).where(Decision.action_type == "finance.send_quote"))).scalars()
        )
    for d in sends:
        assert (await founder.post(b(business, f"/decisions/{d}/approve"), json={})).status_code == 200
    await Worker(services).run_until_idle()

    from projectx.modules.finance import selling

    async with services.db.tenant(bid) as s:  # both end the same day: accept A's renewal and decline B's, by name
        first = await s.scalar(select(Contract.id).where(Contract.title == "Retainer A"))
    rens.sort(key=lambda r: r["contract_id"] != str(first))
    tokens = [selling.quote_url(services, bid, uuid.UUID(r["quote_id"])).rsplit("/", 1)[1] for r in rens]
    assert (await client.post(f"/api/v1/public/quotes/{tokens[0]}/answer", json={"accept": True})).status_code == 200
    assert (await client.post(f"/api/v1/public/quotes/{tokens[1]}/answer", json={"accept": False})).status_code == 200
    await Worker(services).run_until_idle()
    status = {r["id"]: r["status"] for r in (await founder.get(b(business, "/success/renewals"))).json()["items"]}
    assert sorted(status.values()) == ["lost", "renewed"]
    async with services.db.tenant(bid) as s:
        a = await s.scalar(select(Contract).where(Contract.title == "Retainer A"))
        assert a is not None and a.end_date is not None and a.end_date > today + timedelta(days=300)
    health = (await founder.get(b(business, "/success/health"))).json()["items"]
    assert next(h for h in health if h["contact_id"] == str(cid))["status"] == "churned"


async def test_customer_onboarding_starts_on_a_won_deal(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    await _won_deal(founder, business)
    await Worker(services).run_until_idle()
    obs = (await founder.get(b(business, "/success/onboarding"))).json()["items"]
    assert len(obs) == 1 and [s["key"] for s in obs[0]["steps"]] == ["welcome", "kickoff", "first_value", "check_in"]
    for key in ("welcome", "kickoff", "first_value", "check_in"):
        r = await founder.post(b(business, f"/success/onboarding/{obs[0]['id']}/steps/{key}"))
    assert r.json()["status"] == "done"


async def test_help_article_gaps_are_found_and_closed(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        for i in range(4):
            s.add(
                Ticket(
                    business_id=bid,
                    subject="How do I export invoices to CSV?",
                    body=f"q{i}",
                    status="solved",
                    summary="Export invoices CSV",
                    solved_at=utcnow(),
                )
            )
        s.add(Ticket(business_id=bid, subject="Something else", body="q", status="solved", summary="Change logo"))
    await success.weekly(services, bid)
    gaps = (await founder.get(b(business, "/success/article-gaps"))).json()["items"]
    assert len(gaps) == 1 and gaps[0]["tickets"] == 4 and gaps[0]["status"] == "open"
    async with services.db.tenant(bid) as s:
        s.add(Article(business_id=bid, title="Exporting invoices", body="Open Finance, choose CSV export of invoices."))
    await success.daily(services, bid)
    gaps = (await founder.get(b(business, "/success/article-gaps"))).json()["items"]
    assert gaps[0]["status"] == "closed" and gaps[0]["article_id"]
