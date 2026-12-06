"""Legal: clauses expand into templates, the other side's redline is reviewed clause by clause, built-in e-signature
puts the contract in force with an audit trail, IP renewals become tasks, and policies are written and served."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from projectx.kernel.time import today_in
from projectx.modules.legal import drafting
from projectx.modules.legal.models import Contract
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.test_blueprint_gaps import b

LIABILITY = "Each party's total liability is limited to the fees paid in the twelve months before the claim."
PAYMENT = "Invoices are due within thirty days of the invoice date."


async def _contract(services: Services, bid: uuid.UUID, body: str) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        c = Contract(
            business_id=bid,
            kind="customer",
            title="Services agreement",
            counterparty="Northwind",
            source_key=f"t:{uuid.uuid4()}",
            currency=biz.currency,
            body=body,
        )
        s.add(c)
        await s.flush()
        return c.id


async def test_clauses_and_a_redline_reviewed_clause_by_clause(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    for key, title, text, alt in (
        ("liability", "Limitation of liability", LIABILITY, []),
        ("payment", "Payment", PAYMENT, ["Invoices are due within forty-five days of the invoice date."]),
    ):
        r = await founder.put(
            b(business, f"/legal/clauses/{key}"),
            json={"key": key, "title": title, "preferred": text, "acceptable": alt},
        )
        assert r.status_code == 200
    ex = await founder.post(
        b(business, "/legal/clauses/expand"), json={"text": "Terms\n{{clause:payment}}\n{{clause:liability}}"}
    )
    assert PAYMENT in ex.json()["text"] and LIABILITY in ex.json()["text"]
    assert (
        await founder.post(b(business, "/legal/clauses/expand"), json={"text": "{{clause:nope}}"})
    ).status_code == 422

    cid = await _contract(services, bid, ex.json()["text"])
    theirs = (
        ex.json()["text"]
        .replace("thirty days", "forty-five days")
        .replace(LIABILITY, "Each party's liability is unlimited.")
    )
    v = await founder.post(b(business, f"/legal/contracts/{cid}/versions"), json={"body": theirs, "author": "them"})
    assert v.status_code == 201, v.text
    verdicts = {x["clause"]: x["verdict"] for x in v.json()["review"]}
    assert verdicts["liability"] in ("flagged", "removed")
    assert verdicts["payment"] == "acceptable"
    assert any(line.startswith("+") and "forty-five" in line for line in v.json()["diff"])
    ok = await founder.post(b(business, f"/legal/versions/{v.json()['id']}/accept"))
    assert ok.json()["status"] == "accepted"
    versions = (await founder.get(b(business, f"/legal/contracts/{cid}/versions"))).json()["items"]
    assert [x["version"] for x in versions] == [1, 2]
    async with services.db.tenant(bid) as s:
        c = await s.get(Contract, cid)
        assert c is not None and "forty-five" in c.body


async def test_builtin_esignature_puts_the_contract_in_force(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    cid = await _contract(services, bid, "We agree.\n" + PAYMENT)
    req = await founder.post(
        b(business, f"/legal/contracts/{cid}/signatures"),
        json={
            "signers": [
                {"name": "Jo Smith", "email": "jo@northwind.example"},
                {"name": "Sam Lee", "email": "sam@us.example"},
            ]
        },
    )
    assert req.status_code == 201, req.text
    sha = req.json()["sha256"]
    before = len(services.sent_emails)  # type: ignore[attr-defined]
    assert (
        await founder.post(b(business, f"/decisions/{req.json()['decision_id']}/approve"), json={})
    ).status_code == 200
    await Worker(services).run_until_idle()
    mails = [m for m in services.sent_emails[before:] if m["subject"].startswith("Please sign")]  # type: ignore[attr-defined]
    assert len(mails) == 2 and all(sha in m["text"] for m in mails)
    tokens = {m["to"]: m["text"].split("/sign/")[1].split()[0] for m in mails}

    page = (await client.get(f"/api/v1/public/sign/{tokens['jo@northwind.example']}")).json()
    assert page["sha256"] == sha and page["signer"] == "Jo Smith"
    wrong = await client.post(
        f"/api/v1/public/sign/{tokens['jo@northwind.example']}",
        json={"typed_name": "Someone Else", "agree": True, "sha256": sha},
    )
    assert wrong.status_code == 422
    no = await client.post(
        f"/api/v1/public/sign/{tokens['jo@northwind.example']}",
        json={"typed_name": "Jo Smith", "agree": False, "sha256": sha},
    )
    assert no.status_code == 422
    one = await client.post(
        f"/api/v1/public/sign/{tokens['jo@northwind.example']}",
        json={"typed_name": "jo smith", "agree": True, "sha256": sha},
    )
    assert one.json() == {"signed": True, "everyone_signed": False}
    two = await client.post(
        f"/api/v1/public/sign/{tokens['sam@us.example']}", json={"typed_name": "Sam Lee", "agree": True, "sha256": sha}
    )
    assert two.json()["everyone_signed"] is True
    async with services.db.tenant(bid) as s:
        c = await s.get(Contract, cid)
        assert c is not None and c.status == "active" and c.signed_at is not None
    trail = (await founder.get(b(business, f"/legal/contracts/{cid}/signatures"))).json()["items"][0]
    assert trail["status"] == "completed" and all(x["signed_at"] for x in trail["signers"])


async def test_ip_renewals_and_policies(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        today = today_in(biz.timezone)
        slug = biz.slug
    mark = await founder.post(
        b(business, "/legal/ip"),
        json={
            "kind": "trademark",
            "name": "NORTHSTAR",
            "number": "UK000123",
            "jurisdiction": "UK",
            "classes": [9, 42],
            "renewal_due": (today + timedelta(days=60)).isoformat(),
        },
    )
    assert mark.status_code == 201
    await drafting.daily(services, bid)
    await drafting.daily(services, bid)
    async with services.db.tenant(bid) as s:
        tasks = list((await s.execute(select(Decision).where(Decision.action_type == "legal.renew_ip"))).scalars())
        assert len(tasks) == 1
    new_due = (today + timedelta(days=3710)).isoformat()
    done = await founder.post(
        b(business, f"/decisions/{tasks[0].id}/approve"), json={"result": {"new_renewal_due": new_due}}
    )
    assert done.status_code == 200, done.text
    await Worker(services).run_until_idle()
    ip = (await founder.get(b(business, "/legal/ip"))).json()["items"][0]
    assert ip["renewal_due"] == new_due and ip["renewal_decision_id"] is None

    pub = await founder.post(b(business, "/legal/policies/privacy"), json={})
    assert pub.status_code == 201 and "never sell personal data" in pub.json()["body"]
    again = await founder.post(b(business, "/legal/policies/privacy"), json={"body": "Our own words, version two."})
    assert again.json()["version"] == 2
    served = await client.get(f"/api/v1/public/policies/{slug}/privacy")
    assert served.json()["version"] == 2 and served.json()["body"].startswith("Our own words")
    assert (await client.get(f"/api/v1/public/policies/{slug}/terms")).status_code == 404
    assert (await founder.post(b(business, "/legal/policies/manifesto"), json={})).status_code == 422
