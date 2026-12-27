"""What the Sales screens need: slipping deals named and gone from the list the moment they are fixed, proposals read
back as far as they got (and the deal moved on when one goes out), one first email per person, a brief that is never
out of date, a price list that can't be wiped by saving something else, and partners tied to the people they sent."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest

from projectx.kernel.money import format_money
from projectx.kernel.time import utcnow
from projectx.modules.gtm import sales
from projectx.services import Services
from projectx.spine.calendar.service import schedule_event
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.service import Actor
from projectx.spine.safe_fetch import FetchResult
from projectx.spine.tenancy.models import Business
from tests.test_gtm_sales import _approve, _deal, g_, s_

NOBODY = "00000000-0000-7000-8000-000000000009"


async def _run(services: Services) -> None:
    await Worker(services).run_until_idle()


async def _contact(founder: Any, business: dict[str, Any], **over: Any) -> dict[str, Any]:
    body = {
        "email": f"p-{uuid.uuid4().hex[:6]}@lantern.example",
        "name": "Noor Vale",
        "company": "Lantern Rooms",
        "stage": "lead",
    }
    r = await founder.post(g_(business, "/contacts"), json={**body, **over})
    assert r.status_code == 201, r.text
    out: dict[str, Any] = r.json()
    return out


async def test_a_slipping_deal_is_named_and_leaves_the_list_when_it_is_fixed(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    _, did = await _deal(services, founder, business, value=0)
    url = g_(business, f"/deals/{did}")
    await founder.patch(url, json={"expected_close": "2026-01-10", "next_action": "Ring them"})
    await founder.patch(url, json={"next_action_at": (utcnow() - timedelta(days=5)).isoformat()})
    items = (await founder.get(s_(business, "/pipeline/issues"))).json()["items"]
    mine = {i["kind"]: i for i in items if i["deal_id"] == did}
    assert set(mine) == {"no_value", "close_passed", "no_next_step"}
    assert mine["no_next_step"]["detail"] == "The next step is overdue"
    deal = mine["no_value"]["deal"]
    assert (deal["title"], deal["customer_name"]) == ("Launch campaign", "Mira Client") and deal["stage_label"]
    top = (await founder.get(s_(business, "/overview"))).json()
    assert top["need_a_look"] == 1 and top["open_deals"] == 1 and top["currency"] == business["currency"]
    step = top["stages"][0]
    assert step["pipeline_id"] and step["key"] and 0 < step["probability"] < 1 and step["count"] == 1

    # Each fix takes its problem away at once, without waiting for tomorrow's check.
    due = (utcnow() + timedelta(days=2)).isoformat()
    await founder.patch(url, json={"value_minor": 50_000, "next_action": "Send a sample", "next_action_at": due})
    left = (await founder.get(s_(business, "/pipeline/issues"))).json()["items"]
    assert [i["kind"] for i in left if i["deal_id"] == did] == ["close_passed"]
    cleared = (await founder.patch(url, json={"expected_close": None})).json()
    assert cleared["expected_close"] is None and cleared["next_action"] == "Send a sample"
    assert (await founder.get(s_(business, "/pipeline/issues"))).json()["items"] == []
    assert (await founder.post(s_(business, "/pipeline/check"))).json() == {"open": 0, "new": 0, "fixed": 0}
    # A new next step without a day drops the old step's day.
    assert (await founder.patch(url, json={"next_action": "Ask who signs"})).json()["next_action_at"] is None


async def test_a_deal_gets_its_person_later_and_a_stranger_is_refused(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    pipe = (await founder.get(g_(business, "/pipelines"))).json()["items"][0]
    base = {"pipeline_id": pipe["id"], "title": "Coffee for a new office"}
    assert (await founder.post(g_(business, "/deals"), json={**base, "contact_id": NOBODY})).status_code == 422
    did = (await founder.post(g_(business, "/deals"), json=base)).json()["id"]
    person = await _contact(founder, business)
    url = g_(business, f"/deals/{did}")
    assert (await founder.patch(url, json={"contact_id": NOBODY})).status_code == 422
    changed = await founder.patch(url, json={"contact_id": person["id"], "deal_type": "retainer"})
    assert changed.json()["contact_id"] == person["id"] and changed.json()["deal_type"] == "retainer"
    one = (await founder.get(s_(business, f"/deals/{did}"))).json()
    assert one["customer_name"] == "Lantern Rooms" and one["person"]["name"] == "Noor Vale"
    assert one["pipeline"]["stages"] and one["proposals"] == [] and one["made"] == []
    found = (await founder.get(s_(business, "/deals?q=lantern&status=open"))).json()["items"]
    assert [d["id"] for d in found] == [did]
    assert (await founder.get(s_(business, f"/deals/{NOBODY}"))).status_code == 404


async def test_a_proposal_reads_back_and_moves_the_deal_when_it_goes_out(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    _, did = await _deal(services, founder, business, value=0)
    lines = [{"description": "Launch week", "quantity": 2, "unit_minor": 50_000}]
    made = await founder.post(s_(business, f"/deals/{did}/proposal"), json={"lines": lines})
    assert made.status_code == 201, made.text
    p = made.json()
    assert p["status"] == "draft" and p["decision_id"] and p["quote_number"] and p["deal_title"] == "Launch campaign"
    price = next(x["text"] for x in p["sections"] if x["title"] == "Price")
    assert price == f"{format_money(p['total_minor'], p['currency'])} including tax"
    listed = (await founder.get(s_(business, "/proposals"))).json()["items"]
    assert [x["id"] for x in listed] == [p["id"]] and listed[0]["customer_name"] == "Mira Client"
    before = (await founder.get(s_(business, f"/deals/{did}"))).json()
    assert before["stage_key"] == "prospect" and before["value_minor"] == 100_000

    await _approve(founder, business, p["decision_id"])
    await _run(services)
    after = (await founder.get(s_(business, f"/deals/{did}"))).json()
    assert after["stage_key"] == "proposal"  # the board says "proposal" once the customer has it
    assert after["proposals"][0]["status"] == "sent" and after["proposals"][0]["decision_id"] is None
    for record in (did, p["id"]):
        assert (await founder.get(s_(business, f"/lookup/{record}"))).json() == {"kind": "deal", "id": did}
    assert (await founder.get(s_(business, f"/lookup/{NOBODY}"))).status_code == 404


async def test_looking_someone_up_twice_and_only_one_first_email(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def no_page(url: str, **_: Any) -> FetchResult:
        return FetchResult(url=url, status=404, content_type="text/html", text="")

    monkeypatch.setattr(sales, "FETCH", no_page)
    person = await _contact(founder, business, job_title="Office manager")
    cid = person["id"]
    unread = (await founder.get(s_(business, "/leads?show=not_looked_up"))).json()["items"]
    assert cid in [x["id"] for x in unread]
    first = await founder.post(s_(business, f"/research/{cid}"))
    assert first.status_code == 200 and first.json()["fit_score"] == 20
    await founder.patch(s_(business, "/settings"), json={"titles": ["office manager"], "keywords": ["lantern"]})
    again = await founder.post(s_(business, f"/research/{cid}"))  # used to fail once anything had changed
    assert again.status_code == 200 and again.json()["fit_score"] == 100
    assert {"fact": "Works as Office manager", "source": "contact record"} in again.json()["facts"]
    good = (await founder.get(s_(business, "/leads?show=good_fit"))).json()["items"]
    assert [(x["id"], x["fit_score"], x["first_email"]) for x in good] == [(cid, 100, None)]

    a = (await founder.post(s_(business, f"/outreach/{cid}"))).json()
    b = (await founder.post(s_(business, f"/outreach/{cid}"))).json()
    assert a["id"] == b["id"] and a["decision_id"] == b["decision_id"]  # not two drafts and two cards
    lead = (await founder.get(s_(business, f"/leads/{cid}"))).json()
    assert len(lead["first_emails"]) == 1 and lead["first_emails"][0]["decision_id"] == a["decision_id"]
    await founder.post(
        f"/api/v1/b/{business['id']}/decisions/{a['decision_id']}/reject", json={"reason_code": "not_needed"}
    )
    lead = (await founder.get(s_(business, f"/leads/{cid}"))).json()
    assert lead["first_emails"][0]["decision_id"] is None and lead["why_no_email"] is None
    c = (await founder.post(s_(business, f"/outreach/{cid}"))).json()
    assert c["id"] != a["id"]  # a no to the first draft doesn't rule out another
    blocked = await _contact(founder, business, email=None, phone="+15550100", name="No Mail", company=None)
    assert (await founder.get(s_(business, f"/leads/{blocked['id']}"))).json()["why_no_email"] == "No email address"


async def test_the_brief_is_as_of_now_and_notes_need_a_home(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    cid, did = await _deal(services, founder, business)
    ids = []
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        for title, days in (("Tasting", 2), ("First hello", -3)):
            ev, _ = await schedule_event(
                s,
                biz,
                title=title,
                starts_at=utcnow() + timedelta(days=days),
                duration_minutes=30,
                contact_id=uuid.UUID(cid),
                actor=Actor.agent("test"),
            )
            ids.append(str(ev.id))
    await _run(services)
    ahead = (await founder.get(s_(business, "/meetings"))).json()["items"]
    assert [(m["id"], m["customer_name"], m["notes"]) for m in ahead] == [(ids[0], "Mira Client", 0)]
    note = {"text": "TODO: send the menu\nThey like the dark roast.", "event_id": ids[1]}
    assert (await founder.post(s_(business, "/notes"), json=note)).json()["deal_id"] == did
    past = (await founder.get(s_(business, "/meetings?when=past"))).json()["items"]
    assert [(m["id"], m["notes"]) for m in past] == [(ids[1], 1)]
    brief = (await founder.get(s_(business, f"/meetings/{ids[0]}/brief"))).json()
    assert brief["open_deals"][0]["next"] == "send the menu" and brief["last_notes"][0]["actions"]
    assert brief["open_deals"][0]["stage_label"] == "Prospect" and brief["contact_id"] == cid
    for key in ("deal_id", "event_id", "contact_id"):
        stray = await founder.post(s_(business, "/notes"), json={"text": "Loose note", key: NOBODY})
        assert stray.status_code == 404
    lead = (await founder.get(s_(business, f"/leads/{cid}"))).json()
    assert len(lead["meetings"]) == 2 and lead["meeting_notes"][0]["deal_id"] == did
    assert (await founder.get(s_(business, f"/lookup/{ids[0]}"))).json()["kind"] == "meeting"


async def test_the_price_list_keeps_what_it_has(services: Services, founder: Any, business: dict[str, Any]) -> None:
    add = s_(business, "/price-list")
    one = await founder.post(add, json={"line": "Tasting evening", "price_minor": 90_000})
    assert one.status_code == 201 and one.json()["price_list"][0]["price_minor"] == 90_000
    assert (await founder.post(add, json={"line": "tasting evening", "price_minor": 1})).status_code == 409
    await founder.post(add, json={"line": "Weekly delivery", "price_minor": 5_000})
    saved = (
        await founder.patch(s_(business, "/settings"), json={"max_discount_bp": 1000, "titles": [" owner "]})
    ).json()
    assert saved["max_discount_bp"] == 1000 and saved["titles"] == ["owner"] and saved["stale_days"] == 21
    assert len(saved["price_list"]) == 2  # saving a setting never touches the prices

    root = f"/api/v1/b/{business['id']}/strategy/pricing"
    change = (await founder.post(f"{root}/changes", json={"line": "Tasting evening", "new_minor": 95_000})).json()
    test = (await founder.post(f"{root}/tests", json={"line": "Weekly delivery", "test_minor": 6_000})).json()
    rows = {x["line"]: x for x in (await founder.get(s_(business, "/settings"))).json()["price_list"]}
    assert rows["Tasting evening"]["waiting"] == {"decision_id": change["decision_id"], "new_minor": 95_000}
    assert rows["Weekly delivery"]["testing"] is True
    gone = s_(business, "/price-list/remove")
    for line in rows:
        assert (await founder.post(gone, json={"line": line})).status_code == 409
    await founder.post(f"{root}/tests/{test['id']}/stop")
    left = (await founder.post(gone, json={"line": "Weekly delivery"})).json()["price_list"]
    assert [x["line"] for x in left] == ["Tasting evening"]


async def test_a_partner_is_tied_to_the_people_they_send(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    async def partner(name: str) -> str:
        body = {"name": name, "email": "hi@partner.example", "commission_bp": 1000}
        return str((await founder.post(s_(business, "/partners"), json=body)).json()["id"])

    north, south = await partner("Studio North"), await partner("Studio South")
    cid, did = await _deal(services, founder, business, value=150_000)
    row = await founder.post(s_(business, f"/partners/{north}/people/{cid}"))
    assert row.status_code == 201 and row.json()["leads"] == 1 and row.json()["currency"] == business["currency"]
    assert (await founder.post(s_(business, f"/partners/{south}/people/{cid}"))).status_code == 409
    assert (await founder.get(s_(business, f"/leads/{cid}"))).json()["partner"]["name"] == "Studio North"
    undone = await founder.delete(s_(business, f"/partners/{north}/people/{cid}"))
    assert undone.json()["leads"] == 0
    assert (await founder.get(s_(business, f"/leads/{cid}"))).json()["source"] == "manual"

    await founder.post(s_(business, f"/partners/{north}/people/{cid}"))
    changed = await founder.patch(s_(business, f"/partners/{north}"), json={"commission_bp": 2000})
    assert changed.json()["commission_bp"] == 2000
    await founder.patch(g_(business, f"/deals/{did}"), json={"stage_key": "advertiser"})
    await _run(services)
    row = next(x for x in (await founder.get(s_(business, "/partners"))).json()["items"] if x["id"] == north)
    assert row["won_deals"] == 1 and row["commission_minor"] == 30_000
    people = (await founder.get(s_(business, f"/partners/{north}/people"))).json()["items"]
    assert [x["id"] for x in people] == [cid]


async def test_the_public_fact_sheet_opens_only_while_it_is_on(founder: Any, business: dict[str, Any]) -> None:
    page = f"/p/{business['slug']}/media-kit"
    assert (await founder.get(page)).status_code == 404
    await founder.put(s_(business, "/media-kit"), json={"public": True})
    shown = await founder.get(page)
    assert shown.status_code == 200 and business["name"] in shown.text
    await founder.put(s_(business, "/media-kit"), json={"public": False})
    assert (await founder.get(page)).status_code == 404


async def test_the_price_guide_never_mixes_currencies(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    empty = (await founder.get(s_(business, "/price-guide"))).json()
    assert empty["deals"] == 0 and empty["median_won_minor"] is None and empty["won_range_minor"] is None
    pipe = next(p for p in (await founder.get(g_(business, "/pipelines"))).json()["items"] if p["key"] == "advertisers")
    other = "EUR" if business["currency"] != "EUR" else "USD"
    for currency, value in ((business["currency"], 100_000), (other, 9_000_000)):
        body = {"pipeline_id": pipe["id"], "title": "Won", "value_minor": value, "currency": currency}
        did = (await founder.post(g_(business, "/deals"), json=body)).json()["id"]
        await founder.patch(g_(business, f"/deals/{did}"), json={"stage_key": "advertiser"})
    guide = (await founder.get(s_(business, "/price-guide"))).json()
    assert guide["won"] == 1 and guide["median_won_minor"] == 100_000
