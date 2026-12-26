"""What the "contracts and deadlines" screen leans on: a contract list that can be longer than one answer and one
contract whole, the dates read out of a contract named by their contract, settings anyone in the business can read,
versions with their words, a signing record that points at its card, policies listed with what is public and a draft
to read before publishing, the starter rules by name, packs for an auditor listed, and plain refusals where a bad
request used to slip through or crash."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
from sqlalchemy import update

from projectx.modules.legal.models import Contract
from projectx.services import Services
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.test_blueprint_gaps import b

WORDS = "SUPPLY AGREEMENT\n\nBetween Fernbrook Bakery and Oakline Mills. Oakline will deliver flour by 2031-03-01."
NOBODY = "01a2ab41-0000-7000-8000-000000000000"


def _contract(title: str, **more: Any) -> dict[str, Any]:
    return {"kind": "supplier", "title": title, "counterparty": "Oakline Mills", "body": WORDS, **more}


async def _draft(services: Services, bid: uuid.UUID, body: str = WORDS) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        c = Contract(
            business_id=bid,
            kind="customer",
            title="Bread for the cafe",
            counterparty="Pebble Lane Cafe",
            source_key=f"t:{uuid.uuid4()}",
            currency=biz.currency,
            body=body,
        )
        s.add(c)
        await s.flush()
        return c.id


async def test_contracts_come_in_pages_one_opens_whole_and_dates_must_run_forwards(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    backwards = await founder.post(
        b(business, "/legal/contracts"), json=_contract("Backwards", start_date="2031-06-01", end_date="2031-01-01")
    )
    assert backwards.status_code == 422 and "ends before it starts" in backwards.json()["detail"]

    ids = []
    for n in range(3):
        made = await founder.post(
            b(business, "/legal/contracts"),
            json=_contract(f"Flour supply {n}", start_date="2031-01-01", end_date="2031-12-31"),
        )
        assert made.status_code == 201, made.text
        assert made.json()["created_at"] and made.json()["signed_at"] is None
        ids.append(made.json()["id"])

    first = (await founder.get(b(business, "/legal/contracts?limit=2"))).json()
    assert [c["id"] for c in first["items"]] == [ids[2], ids[1]] and first["next_cursor"]
    rest = (await founder.get(b(business, f"/legal/contracts?limit=2&cursor={first['next_cursor']}"))).json()
    assert [c["id"] for c in rest["items"]] == [ids[0]] and rest["next_cursor"] is None

    one = await founder.get(b(business, f"/legal/contracts/{ids[0]}"))
    assert one.status_code == 200 and one.json()["title"] == "Flour supply 0" and one.json()["body"] == WORDS
    assert (await founder.get(b(business, f"/legal/contracts/{NOBODY}"))).status_code == 404

    await Worker(services).run_until_idle()  # the dates are read out of the text in the background
    promises = (await founder.get(b(business, "/legal/obligations"))).json()["items"]
    assert promises and all(p["contract_title"].startswith("Flour supply") for p in promises)


async def test_settings_can_be_read_by_anyone_in_the_business_and_refuse_wording_that_would_break_a_draft(
    founder: Any, business: dict[str, Any]
) -> None:
    read = await founder.get(b(business, "/legal/settings"))
    assert read.status_code == 200, read.text
    got = read.json()
    assert got["renewal_notice_days"] == 14 and got["templates"] == {}
    assert set(got["default_templates"]) == {"customer", "employment", "nda", "demand"}
    assert "counterparty" in got["template_blanks"] and "not legal advice" in got["note"]

    # A field sent empty is left alone; it used to crash.
    same = await founder.put(b(business, "/legal/settings"), json={"renewal_notice_days": None})
    assert same.status_code == 200 and same.json()["renewal_notice_days"] == 14

    broken = await founder.put(b(business, "/legal/settings"), json={"templates": {"nda": "Between {business and us"}})
    assert broken.status_code == 422 and "curly bracket" in broken.json()["detail"]
    unknown = await founder.put(b(business, "/legal/settings"), json={"templates": {"lease": "Any words at all."}})
    assert unknown.status_code == 422

    ok = await founder.put(
        b(business, "/legal/settings"),
        json={
            "templates": {"nda": "Between {business} and {counterparty}. Keep it private."},
            "renewal_notice_days": 21,
        },
    )
    assert ok.status_code == 200, ok.text
    again = (await founder.get(b(business, "/legal/settings"))).json()
    assert again["renewal_notice_days"] == 21 and again["templates"]["nda"].startswith("Between {business}")


async def test_a_clause_keeps_its_short_name_and_a_version_carries_its_words(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    clause = {"key": "payment_terms", "title": "Payment terms", "preferred": "Invoices are payable within 14 days."}
    assert (await founder.put(b(business, "/legal/clauses/payment_terms"), json=clause)).status_code == 200
    renamed = await founder.put(b(business, "/legal/clauses/other_name"), json=clause)  # used to crash
    assert renamed.status_code == 422 and "short name" in renamed.json()["detail"]

    cid = await _draft(services, uuid.UUID(business["id"]))
    theirs = WORDS + "\nInvoices are payable within 60 days."
    v = await founder.post(b(business, f"/legal/contracts/{cid}/versions"), json={"body": theirs, "author": "them"})
    assert v.status_code == 201 and v.json()["body"] == theirs and v.json()["created_at"]
    listed = (await founder.get(b(business, f"/legal/contracts/{cid}/versions"))).json()["items"]
    assert [x["version"] for x in listed] == [1, 2] and listed[0]["body"] == WORDS


async def test_the_signing_record_points_at_its_card_and_the_link_opens_the_web_page(
    services: Services, founder: Any, business: dict[str, Any], client: httpx.AsyncClient
) -> None:
    bid = uuid.UUID(business["id"])
    cid = await _draft(services, bid)
    asked = await founder.post(
        b(business, f"/legal/contracts/{cid}/signatures"),
        json={"signers": [{"name": "Noor Example", "email": "noor@pebble-lane.example"}]},
    )
    assert asked.status_code == 201, asked.text
    trail = (await founder.get(b(business, f"/legal/contracts/{cid}/signatures"))).json()["items"]
    assert trail[0]["status"] == "draft" and trail[0]["decision_id"] == asked.json()["decision_id"]
    assert trail[0]["created_at"] and trail[0]["completed_at"] is None

    before = len(services.sent_emails)  # type: ignore[attr-defined]
    done = await founder.post(b(business, f"/decisions/{asked.json()['decision_id']}/approve"), json={})
    assert done.status_code == 200, done.text
    await Worker(services).run_until_idle()
    mails = [m for m in services.sent_emails[before:] if m["to"] == "noor@pebble-lane.example"]  # type: ignore[attr-defined]
    assert mails, "the signer was emailed"
    link = next(word for word in mails[-1]["text"].split() if "/sign/" in word)
    assert link.startswith(f"{services.settings.web_url}/sign/")
    token = link.rsplit("/sign/", 1)[1]
    page = await client.get(f"/api/v1/public/sign/{token}")
    assert page.status_code == 200 and page.json()["signer"] == "Noor Example" and page.json()["signed"] is False
    signed = await client.post(
        f"/api/v1/public/sign/{token}",
        json={"typed_name": "noor example", "agree": True, "sha256": page.json()["sha256"]},
    )
    assert signed.status_code == 200 and signed.json() == {"signed": True, "everyone_signed": True}
    trail = (await founder.get(b(business, f"/legal/contracts/{cid}/signatures"))).json()["items"]
    assert trail[0]["status"] == "completed" and trail[0]["completed_at"]
    one = (await founder.get(b(business, f"/legal/contracts/{cid}"))).json()
    assert one["status"] == "active" and one["signed_at"]
    # Signed by link, its dated promises are read out like those of a contract added already signed.
    await Worker(services).run_until_idle()
    promises = (await founder.get(b(business, "/legal/obligations"))).json()["items"]
    assert [p["due_date"] for p in promises if p["contract_id"] == str(cid)] == ["2031-03-01"]


async def test_policies_are_listed_a_draft_is_read_before_anything_is_public_and_a_wrong_kind_is_refused(
    services: Services, founder: Any, business: dict[str, Any], client: httpx.AsyncClient
) -> None:
    listed = (await founder.get(b(business, "/legal/policies"))).json()
    assert [p["kind"] for p in listed["items"]] == ["privacy", "terms", "cookies"]
    assert all(p["version"] is None and p["body"] is None for p in listed["items"])
    assert "not legal advice" in listed["note"] and listed["contact_email"] is None

    draft = await founder.post(
        b(business, "/legal/policies/privacy/draft"), json={"contact_email": "hello@fernbrook.example"}
    )
    assert draft.status_code == 200, draft.text
    assert "hello@fernbrook.example" in draft.json()["body"] and "example.com" not in draft.json()["body"]
    slug = business["slug"]
    assert (await client.get(f"/api/v1/public/policies/{slug}/privacy")).status_code == 404  # a draft is not public

    wrong = await founder.post(b(business, "/legal/policies/manifesto"), json={"body": "Words for a kind we lack."})
    assert wrong.status_code == 422  # used to be saved where nobody could read it, or crash
    assert (await founder.post(b(business, "/legal/policies/manifesto/draft"), json={})).status_code == 422

    pub = await founder.post(
        b(business, "/legal/policies/privacy"),
        json={"body": draft.json()["body"], "contact_email": "hello@fernbrook.example"},
    )
    assert pub.status_code == 201, pub.text
    assert pub.json()["url"] == f"{services.settings.web_url}/policies/{slug}/privacy"
    listed = (await founder.get(b(business, "/legal/policies"))).json()
    privacy = listed["items"][0]
    assert privacy["version"] == 1 and privacy["published_at"] and privacy["body"] == draft.json()["body"]
    old = await founder.get(f"/legal/{business['slug']}/privacy")  # the older address leads to the same words
    assert old.status_code == 302 and old.headers["location"] == privacy["url"]
    assert listed["contact_email"] == "hello@fernbrook.example"  # kept for the next policy written
    terms = await founder.post(b(business, "/legal/policies/terms/draft"), json={})
    assert "hello@fernbrook.example" in terms.json()["body"]


async def test_trademark_classes_come_back(founder: Any, business: dict[str, Any]) -> None:
    made = await founder.post(
        b(business, "/legal/ip"),
        json={"kind": "trademark", "name": "Fernbrook", "classes": [30, 43], "renewal_due": "2034-05-01"},
    )
    assert made.status_code == 201, made.text
    got = (await founder.get(b(business, "/legal/ip"))).json()["items"]
    assert got[0]["classes"] == [30, 43]


async def test_rules_are_named_own_rules_are_listed_and_bad_ones_are_refused(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        await s.execute(update(Business).where(Business.id == bid).values(country="GB"))

    impossible = await founder.post(
        b(business, "/compliance/rules"), json={"key": "bad-date", "title": "Impossible date", "yearly": [[2, 30]]}
    )
    assert impossible.status_code == 422 and "no day 30" in impossible.json()["detail"]  # used to crash

    rule = {"key": "waste-return", "title": "Waste carrier return", "authority": "Council", "monthly_day": 12}
    assert (await founder.post(b(business, "/compliance/rules"), json=rule)).status_code == 201
    twice = await founder.post(b(business, "/compliance/rules"), json=rule)
    assert twice.status_code == 409  # the second one used to be saved and then silently ignored

    got = (await founder.get(b(business, "/compliance/rules"))).json()
    assert got["country"] == "GB" and got["note"]
    assert got["starter"] and all(r["title"] and r["off"] is False for r in got["starter"])
    assert [(r["key"], r["title"], r["monthly_day"], r["lead_days"]) for r in got["own"]] == [
        ("custom:waste-return", "Waste carrier return", 12, 14)
    ]

    first = got["starter"][0]["key"]
    assert (await founder.put(b(business, "/compliance/settings"), json={"disabled_rules": [first]})).status_code == 200
    got = (await founder.get(b(business, "/compliance/rules"))).json()
    assert got["disabled_rules"] == [first] and got["starter"][0]["off"] is True

    lic = await founder.post(
        b(business, "/compliance/licences"),
        json={"name": "Food premises registration", "expires_on": "2031-04-30", "lead_days": 45},
    )
    assert lic.status_code == 201
    assert (await founder.get(b(business, "/compliance/licences"))).json()["items"][0]["lead_days"] == 45
    cal = (await founder.get(b(business, "/compliance/calendar"))).json()["items"]
    assert cal and all("filed_at" in i for i in cal)


async def test_packs_for_an_auditor_are_listed_with_their_period(founder: Any, business: dict[str, Any]) -> None:
    assert (await founder.get(b(business, "/compliance/audit-bundles"))).json() == {"items": [], "next_cursor": None}
    for start, end in (("2030-01-01", "2030-06-30"), ("2030-07-01", "2030-12-31")):
        made = await founder.post(b(business, "/compliance/audit-bundles"), json={"start": start, "end": end})
        assert made.status_code == 201 and made.json()["period_start"] == start and made.json()["period_end"] == end
    listed = (await founder.get(b(business, "/compliance/audit-bundles?limit=1"))).json()
    assert listed["items"][0]["period_start"] == "2030-07-01" and listed["items"][0]["download"]
    assert listed["items"][0]["created_at"] and listed["next_cursor"]
    older = (await founder.get(b(business, f"/compliance/audit-bundles?limit=1&cursor={listed['next_cursor']}"))).json()
    assert older["items"][0]["period_start"] == "2030-01-01" and older["next_cursor"] is None
    one = (await founder.get(b(business, f"/compliance/audit-bundles/{listed['items'][0]['id']}"))).json()
    assert one["period_end"] == "2030-12-31"
