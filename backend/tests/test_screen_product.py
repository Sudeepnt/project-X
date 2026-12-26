"""What the Product screens need: watched addresses really are checked (one small job per business), stopped ones
leave the list, an item can be read whole with who asked for it, releases say when they went out and what was in
them, a dropped problem stops being late, and small wrong inputs answer plainly instead of failing."""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import utcnow
from projectx.modules.product import reliability as r
from projectx.modules.product.models import Item
from projectx.services import Services
from projectx.spine import safe_fetch
from projectx.spine.incidents import Incident
from projectx.spine.jobs.models import Job
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification
from tests.test_blueprint_gaps import b

NOBODY = "00000000-0000-0000-0000-000000000009"


async def _item(founder: Any, business: dict[str, Any], title: str, **more: Any) -> str:
    made = await founder.post(b(business, "/product/items"), json={"title": title, **more})
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


async def test_the_minute_check_reaches_every_business_and_stopped_addresses_leave_the_list(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    seen: list[str] = []

    async def down(url: str, expect: str | None) -> tuple[bool, int | None, int, str | None]:
        seen.append(url)
        return False, 503, 12, "HTTP 503"

    monkeypatch.setattr(r, "PROBE", down)
    made = await founder.post(
        b(business, "/product/monitors"),
        json={"name": "Order page", "url": "https://orders.example.com/", "every_minutes": 1, "expect_text": "Basket"},
    )
    first = (await founder.get(b(business, "/product/monitors"))).json()["items"][0]
    assert (first["status"], first["last_checked_at"], first["every_minutes"], first["expect_text"]) == (
        "unknown",
        None,
        1,
        "Basket",
    )
    now = utcnow()
    await r.watch(services, now)
    await r.watch(services, now)  # the same minute twice queues one job
    async with services.db.tenant(bid) as s:
        jobs = (await s.execute(select(Job).where(Job.kind == "product.check_monitors", Job.business_id == bid))).all()
        assert len(jobs) == 1
    await Worker(services).run_until_idle()
    assert seen.count("https://orders.example.com/") == 1  # other businesses' addresses are checked too
    await r.check_due(services, bid, utcnow() + timedelta(minutes=2))
    row = (await founder.get(b(business, "/product/monitors"))).json()["items"][0]
    assert row["status"] == "down" and row["last_error"] == "HTTP 503" and row["uptime_30d"] == 0.0
    assert (await founder.get(b(business, "/executives/product"))).json()["numbers"]["tech"]["monitors_down"] == 1

    await founder.delete(b(business, f"/product/monitors/{made.json()['id']}"))
    assert (await founder.get(b(business, "/product/monitors"))).json()["items"] == []
    assert (await founder.get(b(business, "/executives/product"))).json()["numbers"]["tech"]["monitors_down"] == 0
    assert await r.check_due(services, bid, utcnow() + timedelta(hours=1)) == 0

    async with services.db.tenant(bid) as s:  # old looks are dropped, recent ones kept
        first_check = await s.scalar(select(r.MonitorCheck.id).limit(1))
        await s.execute(
            update(r.MonitorCheck)
            .where(r.MonitorCheck.id == first_check)
            .values(checked_at=utcnow() - timedelta(days=40))
        )
    await r.daily(services, bid)
    async with services.db.tenant(bid) as s:
        assert len((await s.execute(select(r.MonitorCheck.id))).all()) == 1


async def test_why_an_address_did_not_answer_is_said_in_plain_words(monkeypatch: pytest.MonkeyPatch) -> None:
    class ReadTimeout(Exception):
        pass

    for raised, words in (
        (ReadTimeout(), "it took too long to answer"),
        (OSError("[Errno 111] Connect call failed"), "it did not answer"),
        (OSError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate has expired"), "its security certificate is not valid"),
        (ValidationFailed("Couldn't find shop.example"), "Couldn't find shop.example"),
    ):

        async def fail(*_: Any, _raised: Exception = raised, **__: Any) -> None:
            raise _raised

        monkeypatch.setattr(safe_fetch, "fetch_public", fail)
        ok, code, _, why = await r.http_probe("https://shop.example/", None)
        assert (ok, code, why) == (False, None, words)


async def test_an_item_reads_back_whole_and_can_be_corrected(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    contact = (
        await founder.post(
            b(business, "/gtm/contacts"),
            json={"email": f"c-{uuid.uuid4().hex[:6]}@example.com", "name": "Noor Vale", "stage": "customer"},
        )
    ).json()
    await founder.post(
        b(business, "/ops/tickets"),
        json={"subject": "Idea", "body": "Would love a weekly bread box we can pause", "contact_id": contact["id"]},
    )
    await Worker(services).run_until_idle()
    item = (await founder.get(b(business, "/product/items"))).json()["items"][0]
    whole = (await founder.get(b(business, f"/product/items/{item['id']}"))).json()
    assert [(a["subject"], a["customer_name"], a["contact_id"]) for a in whole["asked_by"]] == [
        ("Idea", "Noor Vale", contact["id"])
    ]
    assert whole["bug"] is None and whole["release"] is None and whole["created_at"]

    fixed = await founder.patch(
        b(business, f"/product/items/{item['id']}"), json={"title": "Weekly bread box", "kind": "bug", "effort": None}
    )
    assert fixed.status_code == 200  # a null leaves the field as it was
    assert (fixed.json()["title"], fixed.json()["effort"]) == ("Weekly bread box", item["effort"])
    whole = (await founder.get(b(business, f"/product/items/{item['id']}"))).json()
    assert whole["bug"]["severity"] == "normal" and whole["bug"]["days_to_fix"] is None

    out = await founder.post(
        b(business, "/product/releases"),
        json={"version": "Spring menu", "notes": "You can pause the box.", "item_ids": [item["id"]]},
    )
    assert out.json()["messages_to_approve"] == 1 and out.json()["published_at"]
    listed = (await founder.get(b(business, "/product/releases"))).json()["items"][0]
    assert [c["title"] for c in listed["contents"]] == ["Weekly bread box"] and listed["published_at"]
    whole = (await founder.get(b(business, f"/product/items/{item['id']}"))).json()
    assert whole["release"]["version"] == "Spring menu"
    back = await founder.patch(b(business, f"/product/items/{item['id']}"), json={"status": "idea"})
    assert back.status_code == 409  # what went out stays out

    for path, kind in (
        (f"/product/lookup/{item['id']}", "product_item"),
        (f"/product/lookup/{listed['id']}", "release"),
    ):
        assert (await founder.get(b(business, path))).json()["kind"] == kind
    assert (await founder.get(b(business, f"/product/lookup/{NOBODY}"))).status_code == 404
    assert (await founder.get(b(business, f"/product/items/{NOBODY}"))).status_code == 404


async def test_lists_follow_their_cursor_to_the_end(founder: Any, business: dict[str, Any]) -> None:
    ids = [await _item(founder, business, f"Idea {i}") for i in range(5)]
    for i, item in enumerate(ids[:3]):
        await founder.post(
            b(business, "/product/releases"), json={"version": f"v{i}", "notes": "Out now.", "item_ids": [item]}
        )
        await founder.post(
            b(business, "/incidents"), json={"title": f"Late delivery {i}", "module": "ops", "severity": 0.5}
        )

    async def walk(path: str) -> list[str]:
        out: list[str] = []
        cursor = ""
        while True:
            page = (await founder.get(b(business, f"{path}&limit=2{cursor}"))).json()
            assert len(page["items"]) <= 2
            out += [x["id"] for x in page["items"]]
            if not page["next_cursor"]:
                return out
            cursor = f"&cursor={page['next_cursor']}"

    everything = await walk("/product/items?status=idea,planned,building,shipped,wont_do")
    assert len(everything) == len(set(everything)) and set(everything) == set(ids)
    assert len(await walk("/product/releases?x=1")) == 3
    assert len(set(await walk("/incidents?status=open"))) == 3
    assert (await founder.get(b(business, "/incidents?limit=1"))).json()["open_count"] == 3
    assert (await founder.get(b(business, "/incidents?module=finance"))).json()["items"] == []
    assert len((await founder.get(b(business, "/incidents?module=ops&status=open"))).json()["items"]) == 3
    assert (await founder.get(b(business, "/product/items?cursor=nonsense"))).status_code == 422


async def test_a_dropped_problem_is_not_late_and_two_people_may_open_the_list_at_once(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    late = await _item(founder, business, "The oven timer is broken", kind="bug")
    async with services.db.tenant(bid) as s:
        await s.execute(update(Item).where(Item.id == uuid.UUID(late)).values(created_at=utcnow() - timedelta(days=30)))
    both = await asyncio.gather(*(founder.get(b(business, "/product/bugs?show=open")) for _ in range(4)))
    assert [x.status_code for x in both] == [200] * 4
    row = both[0].json()["items"][0]
    assert row["overdue"] is True and row["status"] == "idea" and row["reported_at"]
    await founder.patch(b(business, f"/product/items/{late}"), json={"status": "wont_do"})
    assert (await founder.get(b(business, "/product/bugs?show=open"))).json()["items"] == []
    assert (await founder.get(b(business, "/product/bugs"))).json()["items"][0]["overdue"] is False
    numbers = (await founder.get(b(business, "/executives/product"))).json()["numbers"]
    assert numbers["open_bugs"] == 0 and numbers["tech"]["open_bugs"] == 0

    done = await _item(founder, business, "Wrong price on the menu", kind="bug")
    await founder.post(
        b(business, "/product/releases"), json={"version": "Menu", "notes": "Fixed.", "item_ids": [done]}
    )
    await Worker(services).run_until_idle()
    fixed = (await founder.get(b(business, "/product/bugs?show=fixed"))).json()["items"]
    assert [(x["item_id"], x["days_to_fix"]) for x in fixed] == [(done, 0)]


async def test_usage_steps_come_from_what_arrives_and_the_key_changes_only_on_a_write(
    founder: Any, business: dict[str, Any], client: Any
) -> None:
    key = (await founder.get(b(business, "/product/analytics/key"))).json()["key"]
    assert (await founder.get(b(business, "/product/analytics/key?rotate=true"))).json()["key"] == key
    sent = await client.post(
        f"/api/v1/public/analytics/{key}",
        json={
            "events": [
                {
                    "name": "ordered",
                    "user": "a",
                    "at": (utcnow() - timedelta(hours=1)).replace(tzinfo=None).isoformat(),
                },
                {"name": "ordered", "user": "b"},
                {"name": "came_back", "user": "a"},
            ]
        },
    )
    assert sent.json() == {"accepted": 3}  # a time without a zone is read as UTC, not a failure
    seen = (await founder.get(b(business, "/product/analytics"))).json()["events"]
    assert [(e["name"], e["users"]) for e in seen] == [("ordered", 2), ("came_back", 1)] and seen[0]["last_at"]
    assert (await founder.put(b(business, "/product/analytics/funnel"), json={"funnel": [" "]})).status_code == 422
    kept = await founder.put(b(business, "/product/analytics/funnel"), json={"funnel": [" ordered ", "came_back"]})
    assert kept.json() == {"funnel": ["ordered", "came_back"]}
    fresh = (await founder.post(b(business, "/product/analytics/key"))).json()["key"]
    assert fresh != key
    old = await client.post(f"/api/v1/public/analytics/{key}", json={"events": [{"name": "x", "user": "a"}]})
    assert old.status_code == 404


async def test_a_mistake_written_by_hand_does_not_claim_the_ai_was_held_back(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    made = await founder.post(
        b(business, "/incidents"), json={"title": "Two cakes went to the wrong house", "module": "ops", "severity": 0.5}
    )
    assert (await founder.get(b(business, f"/product/lookup/{made.json()['id']}"))).json()["kind"] == "incident"
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        assert await s.scalar(select(Incident.id)) is not None
        note = await s.scalar(select(Notification).where(Notification.kind == "incident.opened"))
    assert note is not None and "freedom" not in note.body and "why it happened" in note.body
