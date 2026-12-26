"""What was typed in can be corrected and taken away again: rights and licences, calendar events, talks, events,
journalists and a website."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from projectx.kernel.time import utcnow
from projectx.modules.compliance.service import ComplianceItem, plan
from projectx.modules.gtm import media, reputation
from projectx.services import Services
from projectx.spine.calendar.models import Reminder
from projectx.spine.decisions.models import Decision
from projectx.spine.tenancy.models import Business


def b(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


async def test_a_right_and_a_licence_are_corrected_and_removed(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    ip = {"kind": "trademark", "name": "Hillsde", "number": "1"}
    made = (await founder.post(b(business, "/legal/ip"), json=ip)).json()["id"]
    path = b(business, f"/legal/ip/{made}")
    assert (await founder.patch(path, json={**ip, "name": "Hillside"})).status_code == 200
    assert (await founder.get(b(business, "/legal/ip"))).json()["items"][0]["name"] == "Hillside"
    assert (await founder.delete(path)).status_code == 204
    assert (await founder.get(b(business, "/legal/ip"))).json()["items"] == []
    assert (await founder.delete(path)).status_code == 404

    soon = (utcnow() + timedelta(days=10)).date()
    lic = {"name": "Food licence", "expires_on": soon.isoformat()}
    made = (await founder.post(b(business, "/compliance/licences"), json=lic)).json()["id"]

    async def renewals() -> list[str]:
        async with services.db.tenant(bid) as s:
            one = await s.get(Business, bid)
            assert one is not None
            await plan(s, one, utcnow().date())
            rows = await s.scalars(select(ComplianceItem.period).where(ComplianceItem.rule_key == f"licence:{made}"))
            return list(rows)

    assert await renewals() == [soon.isoformat()]
    later = (soon + timedelta(days=2)).isoformat()
    path = b(business, f"/compliance/licences/{made}")
    assert (await founder.patch(path, json={**lic, "expires_on": later})).status_code == 200
    assert await renewals() == [later]  # the old date's renewal went with it
    assert (await founder.delete(path)).status_code == 204
    assert await renewals() == []


async def test_the_words_of_an_event_change_and_people_hear_only_after_a_yes(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    event = {
        "title": "Tasting",
        "starts_at": (utcnow() + timedelta(days=3)).isoformat(),
        "duration_minutes": 30,
        "attendees": [{"email": "ana@guest.example", "name": "Ana"}],
    }
    made = (await founder.post(b(business, "/calendar/events"), json=event)).json()
    first = made["invite_decision_id"]
    path = b(business, f"/calendar/events/{made['id']}")
    words = {"title": "Tasting", "kind": "meeting", "attendees": event["attendees"]}
    same = (await founder.patch(path, json=words)).json()
    assert same["invite_decision_id"] == first  # nothing changed, nothing asked again
    new = (await founder.patch(path, json={**words, "title": "Coffee tasting", "location": "The shop"})).json()
    assert (new["title"], new["location"]) == ("Coffee tasting", "The shop")
    assert new["invite_state"] == "waiting" and new["invite_decision_id"] != first
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        old = await s.get(Decision, uuid.UUID(first))
        assert old is not None and old.status == "cancelled"
        assert await s.scalar(select(Reminder.title).where(Reminder.event_id == uuid.UUID(made["id"]))) == (
            "Coffee tasting"
        )
    alone = (await founder.patch(path, json={**words, "attendees": []})).json()
    assert alone["attendees"] == [] and alone["invite_state"] is None
    await founder.post(f"{path}/cancel")
    assert (await founder.patch(path, json=words)).status_code == 409


async def test_talks_events_and_journalists_are_removed_unless_someone_counts_on_them(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    talks = b(business, "/gtm/speaking/talks")
    talk = (await founder.post(talks, json={"event": "Bean Con"})).json()["id"]
    day = (utcnow() + timedelta(days=40)).date()
    await founder.post(f"{talks}/{talk}/status", json={"status": "accepted", "event_date": day.isoformat()})
    moved = (day + timedelta(days=1)).isoformat()
    body = {"event": "Bean Con 2", "url": "https://bean.example", "event_date": moved}
    assert (await founder.patch(f"{talks}/{talk}", json=body)).json()["event_date"] == moved

    async def reminders() -> list[str]:
        async with services.db.tenant(bid) as s:
            return list(await s.scalars(select(Reminder.title).where(Reminder.dedupe_key == f"talk:{talk}")))

    assert await reminders() == ["Speaking at Bean Con 2"]
    assert (await founder.delete(f"{talks}/{talk}")).status_code == 204
    assert await reminders() == []

    async with services.db.tenant(bid) as s:
        ev = media.MarketingEvent(business_id=bid, slug="a", title="Open day", starts_at=utcnow() + timedelta(days=5))
        busy = media.MarketingEvent(business_id=bid, slug="b", title="Class", starts_at=utcnow() + timedelta(days=5))
        j = reputation.Journalist(business_id=bid, name="Ana Reed", outlet="Post", email="ana@post.example")
        k = reputation.Journalist(business_id=bid, name="Bo Lind", outlet="Post", email="bo@post.example")
        s.add_all([ev, busy, j, k])
        await s.flush()
        s.add(media.Registration(business_id=bid, event_id=busy.id, contact_id=uuid.uuid4()))
        s.add(reputation.Pitch(business_id=bid, story_id=uuid.uuid4(), journalist_id=k.id, body="Hello"))
        ids = [str(x.id) for x in (ev, busy, j, k)]
    got = [(await founder.delete(b(business, f"/gtm/events/{x}"))).status_code for x in ids[:2]]
    got += [(await founder.delete(b(business, f"/gtm/press/journalists/{x}"))).status_code for x in ids[2:]]
    assert got == [204, 409, 204, 409]


async def test_a_website_comes_off_the_internet_before_it_is_deleted(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    from projectx.spine.jobs.worker import Worker

    sites = b(business, "/product/sites")
    site = (await founder.post(sites, json={"theme": "clean"})).json()["id"]
    card = (await founder.post(f"{sites}/{site}/publish")).json()["decision_id"]
    await founder.post(b(business, f"/decisions/{card}/approve"), json={})
    await Worker(services).run_until_idle()
    page = f"/s/{business['slug']}"
    assert (await client.get(page)).status_code == 200
    assert (await founder.delete(f"{sites}/{site}")).status_code == 409
    waiting = (await founder.post(f"{sites}/{site}/publish")).json()["decision_id"]
    down = await founder.post(f"{sites}/{site}/take-down")
    assert down.json()["status"] == "draft" and down.json()["live_url"] is None
    assert (await client.get(page)).status_code == 404
    assert (await founder.get(b(business, f"/decisions/{waiting}"))).json()["status"] == "cancelled"
    assert (await founder.delete(f"{sites}/{site}")).status_code == 204
    assert (await founder.get(sites)).json()["items"] == []


async def test_what_search_shows_and_how_to_reach_us_are_set_on_the_website(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    from projectx.spine.jobs.worker import Worker

    made = (await founder.post(b(business, "/product/sites"), json={"theme": "clean"})).json()
    path = b(business, f"/product/sites/{made['id']}")
    words = "Fresh coffee, roasted by hand every morning and sent to offices the same day."
    pages = [{**p, "description": words} for p in made["pages"]]
    bad = await founder.patch(path, json={"details": {"email": "not one"}})
    assert bad.status_code == 422
    details = {"email": "hello@hillside.example", "phone": "+44 20 7946 0000", "primary": "#114433"}
    seen = (await founder.patch(path, json={"pages": pages, "details": details})).json()
    assert seen["settings"]["email"] == details["email"] and seen["pages"][0]["description"] == words
    card = (await founder.post(f"{path}/publish")).json()["decision_id"]
    await founder.post(b(business, f"/decisions/{card}/approve"), json={})
    await Worker(services).run_until_idle()
    page = (await client.get(f"/s/{business['slug']}")).text
    assert f'<meta name="description" content="{words}">' in page
    assert 'href="mailto:hello@hillside.example"' in page and "#114433" in page and '"telephone"' in page
    assert details["email"] in (await client.get(f"/s/{business['slug']}/llms.txt")).text
    audit = (await founder.post(b(business, "/gtm/visibility/audit"))).json()
    ok = {c["check"]: c["ok"] for c in audit["checks"]}
    assert ok["descriptions"] and ok["contact_details"]
