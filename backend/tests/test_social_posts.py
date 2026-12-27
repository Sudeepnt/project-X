"""A post a person looks after by hand: its own words, its time, stopping it, taking it down."""

from __future__ import annotations

import io
import uuid
from datetime import timedelta
from typing import Any

import pytest
from PIL import Image
from sqlalchemy import select, update

from projectx.kernel.time import utcnow
from projectx.modules.gtm import posts_desk
from projectx.modules.gtm.channels.adapters.base import PlatformRejected
from projectx.modules.gtm.channels.adapters.simulator import SimulatorAdapter
from projectx.modules.gtm.models import ChannelAccount, ContentItem, Post
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.models import Job
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.conftest import new_business
from tests.test_gtm_publishing import gtm
from tests.test_human_help import _operator, _staff
from tests.test_screen_staff import _assign


async def _accounts(founder: Any, business: dict[str, Any], *platforms: str) -> None:
    for platform in platforms:
        res = await founder.post(gtm(business, "/channels/practice"), json={"platform": platform, "followers": 500})
        assert res.status_code == 201, res.text


async def _write(services: Services, founder: Any, business: dict[str, Any], **body: Any) -> dict[str, Any]:
    """Write a post and let the writer, the checks and the card run. Nothing goes out."""
    when = (utcnow() + timedelta(days=2)).isoformat()
    # Words nobody posted yet: the same text on two businesses' accounts is stopped on purpose.
    fresh = " ".join(uuid.uuid4().hex[i : i + 6] for i in range(0, 30, 6))
    own = {"title": f"Roast {fresh}", "idea": f"We roast {fresh} on Tuesdays."}
    body = {**own, "platforms": ["x"], "planned_for": when} | body
    res = await founder.post(gtm(business, "/content"), json=body)
    assert res.status_code == 201, res.text
    await Worker(services).run_until_idle()
    return await _item(founder, business, res.json()["id"])


async def _item(founder: Any, business: dict[str, Any], item_id: str) -> dict[str, Any]:
    res = await founder.get(gtm(business, f"/content/{item_id}"))
    assert res.status_code == 200, res.text
    out: dict[str, Any] = res.json()
    return out


async def _approve(services: Services, founder: Any, business: dict[str, Any], item: dict[str, Any]) -> None:
    res = await founder.post(f"/api/v1/b/{business['id']}/decisions/{item['decision_id']}/approve", json={})
    assert res.status_code == 200, res.text
    await Worker(services).run_until_idle()


async def _jobs(services: Services, business: dict[str, Any], post_id: str) -> list[Job]:
    async with services.db.session() as s:
        rows = await s.scalars(select(Job).where(Job.kind == "gtm.publish", Job.payload.contains({"post_id": post_id})))
        return list(rows)


async def test_moving_a_post_that_waits_to_go_out_moves_it(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    await _accounts(founder, business, "x")
    item = await _write(services, founder, business)
    await _approve(services, founder, business, item)
    (post,) = (await _item(founder, business, item["id"]))["posts"]
    assert post["status"] == "queued"

    later = utcnow() + timedelta(days=5)
    res = await founder.patch(gtm(business, f"/content/{item['id']}"), json={"planned_for": later.isoformat()})
    assert res.status_code == 200, res.text
    (moved,) = (await _item(founder, business, item["id"]))["posts"]
    assert moved["scheduled_at"] == later.isoformat()
    (job,) = await _jobs(services, business, post["id"])
    assert abs((job.run_at - later).total_seconds()) < 1

    # Moved to now, it goes out now.
    res = await founder.patch(gtm(business, f"/content/{item['id']}"), json={"planned_for": utcnow().isoformat()})
    assert res.status_code == 200, res.text
    await Worker(services).run_until_idle()
    (sent,) = (await _item(founder, business, item["id"]))["posts"]
    assert sent["status"] == "published"


async def test_moving_a_post_before_it_is_approved_updates_its_card(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    await _accounts(founder, business, "x")
    item = await _write(services, founder, business)
    later = (utcnow() + timedelta(days=9)).replace(hour=12, minute=0, second=0, microsecond=0)
    res = await founder.patch(gtm(business, f"/content/{item['id']}"), json={"planned_for": later.isoformat()})
    assert res.status_code == 200, res.text
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        card = await s.get(Decision, uuid.UUID(item["decision_id"]))
    assert card is not None and card.status == "pending"
    assert f"{later:%d %b}" in str(card.why_now)
    assert card.expires_at == later + timedelta(hours=12)


async def test_an_archived_post_does_not_go_out(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    await _accounts(founder, business, "x")  # no Telegram account: that version waits on a "post it yourself" card
    item = await _write(services, founder, business, platforms=["x", "telegram"])
    async with services.db.tenant(bid) as s:
        by_hand = await s.scalar(select(Decision).where(Decision.action_type == "gtm.publish_manual"))
    assert by_hand is not None and by_hand.status == "pending"
    await _approve(services, founder, business, item)

    res = await founder.post(gtm(business, f"/content/{item['id']}/archive"))
    assert res.status_code == 200, res.text
    async with services.db.tenant(bid) as s:
        post = await s.scalar(select(Post).where(Post.content_id == uuid.UUID(item["id"])))
        card = await s.get(Decision, by_hand.id)
    assert post is not None and post.status == "cancelled"
    assert card is not None and card.status == "cancelled"
    async with services.db.session() as s:
        for job in await s.scalars(select(Job).where(Job.kind == "gtm.publish")):
            job.run_at = utcnow()
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        after = await s.get(Post, post.id)
        shown = await s.get(ContentItem, uuid.UUID(item["id"]))
    assert after is not None and after.published_at is None
    assert shown is not None and shown.status == "archived"


WORDS = "We open at seven tomorrow. Come by for the first cup of {}.\n\nThe door on the side street is the one to use."


def _words() -> str:
    return WORDS.format(" ".join(uuid.uuid4().hex[i : i + 5] for i in range(0, 30, 5)))


async def test_a_person_can_post_exactly_their_own_words(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    await _accounts(founder, business, "x", "linkedin", "instagram")
    words = _words()
    item = await _write(
        services, founder, business, title="", idea="", words=words, platforms=["x", "linkedin", "instagram"]
    )
    assert item["state"] == "to_approve" and item["card_id"] == item["decision_id"]
    assert item["title"].startswith("We open at seven tomorrow. Come by") and item["ai_generated"] is False
    by = {v["platform"]: v for v in item["variants"]}
    assert {v["text"] for v in by.values()} == {words}, "nothing added, not even an AI note"
    assert by["x"]["format"] == "text_post" and not by["x"]["media"]
    assert by["instagram"]["format"] == "feed_image" and by["instagram"]["media"], "it needs a picture: we draw one"

    # Too long for X: it goes on as a thread, and nothing is lost.
    long = " ".join(f"{_words()} And that is part {n}." for n in range(4))
    item = await _write(services, founder, business, words=long, platforms=["x", "linkedin"])
    by = {v["platform"]: v for v in item["variants"]}
    parts = [by["x"]["text"], *by["x"]["thread"]]
    assert len(parts) > 2 and all(len(p) <= 280 for p in parts)
    assert " ".join(" ".join(parts).split()) == " ".join(long.split())
    assert by["linkedin"]["text"] == long and not by["linkedin"]["thread"]

    # Handed to the writer after all: the person's words are what it works from.
    res = await founder.post(gtm(business, f"/content/{item['id']}/regenerate"))
    assert res.status_code == 200, res.text
    await Worker(services).run_until_idle()
    again = await _item(founder, business, item["id"])
    assert again["ai_generated"] is True and again["source_ref"]["summary"] == long[:2000]


async def test_their_own_picture_goes_on_the_platforms_that_show_it(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    await _accounts(founder, business, "x", "linkedin", "instagram", "youtube")
    png = Image.new("RGB", (400, 500), "navy")
    data = io.BytesIO()
    png.save(data, "PNG")
    res = await founder.client.post(
        gtm(business, "/assets"),
        files={"file": ("cup.png", data.getvalue(), "image/png")},
        headers={"x-csrf-token": founder.csrf},
    )
    assert res.status_code == 201, res.text
    key = res.json()["storage_key"]
    body = {"words": _words(), "media": [{"key": key, "alt_text": "A cup"}]}
    item = await _write(services, founder, business, **body, platforms=["x", "linkedin", "instagram"])
    for v in item["variants"]:
        assert v["format"] == "feed_image" and [m["key"] for m in v["media"]] == [key], v["platform"]
        assert v["media"][0]["alt_text"] == "A cup" and v["media"][0]["url"]

    # YouTube has no use for a picture: said before anything is made, not after.
    res = await founder.post(gtm(business, "/content"), json={**body, "platforms": ["youtube"]})
    assert res.status_code == 422 and "YouTube" in res.text
    res = await founder.post(gtm(business, "/content"), json={**body, "platforms": ["x", "youtube"]})
    assert res.status_code == 201 and res.json()["left_out"] == ["YouTube"]
    # Nobody else's file, and nothing at all.
    res = await founder.post(
        gtm(business, "/content"), json={"words": "Hi", "media": [{"key": "other/x.png"}], "platforms": ["x"]}
    )
    assert res.status_code == 422
    assert (await founder.post(gtm(business, "/content"), json={"platforms": ["x"]})).status_code == 422


async def test_stopping_a_post_and_using_it_again(services: Services, founder: Any, business: dict[str, Any]) -> None:
    await _accounts(founder, business, "x", "linkedin")
    item = await _write(services, founder, business, words=_words(), platforms=["x", "linkedin"])
    await _approve(services, founder, business, item)
    ready = await _item(founder, business, item["id"])
    assert ready["state"] == "scheduled" and len(ready["posts"]) == 2

    # One platform only: the other still goes.
    first = next(p for p in ready["posts"] if p["platform"] == "x")
    res = await founder.post(gtm(business, f"/posts/{first['id']}/take-down"), json={})
    assert res.status_code == 200 and res.json()["status"] == "cancelled"
    assert (await _item(founder, business, item["id"]))["state"] == "scheduled"

    res = await founder.post(gtm(business, f"/content/{item['id']}/stop"))
    assert res.status_code == 200 and res.json()["state"] == "draft"
    stopped = await _item(founder, business, item["id"])
    assert {p["status"] for p in stopped["posts"]} == {"cancelled"}
    assert not [j for p in stopped["posts"] for j in await _jobs(services, business, p["id"]) if j.status == "queued"]

    # A new time asks again, and a yes sends the very same posts once.
    when = (utcnow() + timedelta(days=3)).isoformat()
    res = await founder.patch(gtm(business, f"/content/{item['id']}"), json={"planned_for": when})
    assert res.status_code == 200 and res.json()["state"] == "to_approve", res.text
    back = await _item(founder, business, item["id"])
    await _approve(services, founder, business, back)
    res = await founder.patch(gtm(business, f"/content/{item['id']}"), json={"planned_for": utcnow().isoformat()})
    assert res.status_code == 200, res.text
    await Worker(services).run_until_idle()
    out = await _item(founder, business, item["id"])
    assert out["state"] == "published" and {p["status"] for p in out["posts"]} == {"published"}
    assert {p["id"] for p in out["posts"]} == {p["id"] for p in ready["posts"]}
    res = await founder.patch(gtm(business, f"/content/{item['id']}"), json={"planned_for": when})
    assert res.status_code == 422, "it is already posted"
    assert (await founder.post(gtm(business, f"/content/{item['id']}/regenerate"))).status_code == 422


async def test_a_missed_or_refused_post_can_be_asked_about_again(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _accounts(founder, business, "x")
    item = await _write(services, founder, business, words=_words())
    async with services.db.tenant(bid) as s:  # nobody answered in time
        card = await s.get(Decision, uuid.UUID(item["decision_id"]))
        assert card is not None
        card.status = "expired"
    assert (await _item(founder, business, item["id"]))["state"] == "missed"
    listed = (await founder.get(gtm(business, "/content"))).json()
    assert [i["state"] for i in listed["items"]] == ["missed"] and listed["more"] is False
    res = await founder.post(gtm(business, f"/content/{item['id']}/check"))
    assert res.status_code == 200 and res.json()["state"] == "to_approve", res.text
    assert (await founder.post(gtm(business, f"/content/{item['id']}/check"))).status_code == 409

    now = await _item(founder, business, item["id"])
    res = await founder.post(f"/api/v1/b/{bid}/decisions/{now['card_id']}/reject", json={"reason_code": "bad_timing"})
    assert res.status_code == 200, res.text
    assert (await _item(founder, business, item["id"]))["state"] == "turned_down"

    # Too long for the platform: blocked, and after shortening it, asked about.
    res = await founder.patch(gtm(business, f"/variants/{now['variants'][0]['id']}"), json={"text": "x" * 400})
    assert res.status_code == 200
    res = await founder.post(gtm(business, f"/content/{item['id']}/check"))
    assert res.status_code == 200 and res.json()["state"] == "blocked", res.text
    await founder.patch(gtm(business, f"/variants/{now['variants'][0]['id']}"), json={"text": _words()})
    res = await founder.post(gtm(business, f"/content/{item['id']}/check"))
    assert res.json()["state"] == "to_approve"

    # Yesterday is not a time to post at, and the business's own closed days hold.
    path = gtm(business, f"/content/{item['id']}")
    past = (utcnow() - timedelta(days=1)).isoformat()
    assert (await founder.patch(path, json={"planned_for": past})).status_code == 422
    closed = (utcnow() + timedelta(days=6)).replace(hour=12)
    res = await founder.post(
        gtm(business, "/restrictions"),
        json={"kind": "blackout_dates", "label": "Closed", "params": {"dates": [closed.date().isoformat()]}},
    )
    assert res.status_code in (200, 201), res.text
    res = await founder.patch(path, json={"planned_for": closed.isoformat()})
    assert res.status_code == 422 and "blackout" in res.text


async def test_taking_a_published_post_down(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: Any
) -> None:
    await _accounts(founder, business, "x", "linkedin")
    item = await _write(services, founder, business, words=_words(), platforms=["x", "linkedin"])
    await _approve(services, founder, business, item)
    await founder.patch(gtm(business, f"/content/{item['id']}"), json={"planned_for": utcnow().isoformat()})
    await Worker(services).run_until_idle()
    posts = {p["platform"]: p for p in (await _item(founder, business, item["id"]))["posts"]}

    res = await founder.post(gtm(business, f"/posts/{posts['x']['id']}/take-down"), json={})
    assert res.status_code == 200 and res.json()["take_down"] == "asked"
    await Worker(services).run_until_idle()

    async def no(self: Any, ctx: Any, external_id: str) -> None:
        raise PlatformRejected("LinkedIn didn't allow it")

    monkeypatch.setattr(SimulatorAdapter, "delete", no)
    await founder.post(gtm(business, f"/posts/{posts['linkedin']['id']}/take-down"), json={})
    await Worker(services).run_until_idle()
    after = {p["platform"]: p for p in (await _item(founder, business, item["id"]))["posts"]}
    assert after["x"]["status"] == "deleted"
    assert after["linkedin"]["status"] == "published" and "didn't allow" in after["linkedin"]["take_down"]
    feed = (await founder.get(f"/api/v1/b/{business['id']}/notifications")).json()["items"]
    told = next(n for n in feed if n["kind"] == "post.not_deleted")
    assert told["link"] == f"/content?item={item['id']}"

    # They deleted it there themselves.
    res = await founder.post(gtm(business, f"/posts/{posts['linkedin']['id']}/take-down"), json={"gone": True})
    assert res.json()["status"] == "deleted" and res.json()["take_down"] is None
    assert (await _item(founder, business, item["id"]))["state"] == "removed"


async def test_posts_go_to_the_account_that_was_chosen_never_to_a_practice_one(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _accounts(founder, business, "facebook")

    async def page(name: str, **more: Any) -> str:
        async with services.db.tenant(bid) as s:
            row = ChannelAccount(business_id=bid, platform="facebook", external_id=name, name=name, status="connected")
            row.settings = {"provider": "simulator"} | more
            s.add(row)
            await s.flush()
            return str(row.id)

    async def posts_to() -> str | None:
        found = (await founder.get(gtm(business, "/channels"))).json()["platforms"]
        out: str | None = next(p["posts_to"] for p in found if p["key"] == "facebook")
        return out

    first, second = await page("Bakery"), await page("Bakery wholesale")  # one login brought two Pages
    assert await posts_to() == first
    res = await founder.post(gtm(business, f"/channels/accounts/{second}/main"))
    assert res.status_code == 200, res.text
    assert await posts_to() == second
    item = await _write(services, founder, business, words=_words(), platforms=["facebook"])
    assert item["variants"][0]["account_id"] == second

    # Its login ran out: posts wait for a person. They don't slip to the other Page or to the practice account.
    async with services.db.tenant(bid) as s:
        row = await s.get(ChannelAccount, uuid.UUID(second))
        assert row is not None
        row.status = "expired"
    assert await posts_to() is None
    item = await _write(services, founder, business, words=_words(), platforms=["facebook"])
    assert item["state"] == "by_hand" and list(item["hand_cards"]) == [item["variants"][0]["id"]]


async def test_the_desk_sees_posting_across_businesses(
    services: Services, app: Any, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff)
    await _assign(staff, business, asha)
    other = await new_business(founder, name="Not hers")
    await _accounts(founder, business, "x", "linkedin")
    words = _words()
    item = await _write(services, founder, business, words=words, platforms=["x", "linkedin"])

    async def row() -> dict[str, Any]:
        res = await asha.get("/api/v1/bench/posts")
        assert res.status_code == 200, res.text
        assert words[:40] not in res.text, "never a post's words"
        (only,) = res.json()["items"]
        assert only["business_id"] == str(bid)
        found: dict[str, Any] = only
        return found

    seen = await row()
    assert seen["needs"] == "answer" and seen["to_approve"] == 1 and seen["my_role"] == "primary"
    remind = f"/api/v1/bench/posts/{bid}/remind"
    assert (await asha.post(remind, json={"about": "reconnect"})).status_code == 409, "nothing to reconnect"
    assert (await asha.post(remind, json={"about": "answer"})).status_code == 202
    assert (await asha.post(remind, json={"about": "answer"})).status_code == 409, "once a day"
    feed = (await founder.get(f"/api/v1/b/{bid}/notifications")).json()["items"]
    assert any(n["kind"] == "post.remind_answer" and n["title"] == "A post waits for your yes" for n in feed)

    await _approve(services, founder, business, item)
    posts = {p["platform"]: p["id"] for p in (await _item(founder, business, item["id"]))["posts"]}
    async with services.db.tenant(bid) as s:
        for platform, progress in (("x", {}), ("linkedin", {"sending": "part0"})):
            post = await s.get(Post, uuid.UUID(posts[platform]))
            assert post is not None
            post.status, post.last_error, post.progress = "failed", "The platform said no", progress
    seen = await row()
    assert seen["needs"] == "failed" and seen["failed_total"] == 2
    assert {f["platform"]: f["can_retry"] for f in seen["failed"]} == {"x": True, "linkedin": False}
    again = "/api/v1/bench/posts/{}/{}/retry"
    assert (await asha.post(again.format(bid, posts["linkedin"]))).status_code == 409
    assert (await asha.post(again.format(bid, posts["x"]))).status_code == 200
    await Worker(services).run_until_idle()
    states = {p["platform"]: p["status"] for p in (await _item(founder, business, item["id"]))["posts"]}
    assert states == {"x": "published", "linkedin": "failed"}

    # Only their own clients, and only our own people.
    assert (await asha.post(again.format(other["id"], posts["x"]))).status_code == 404
    assert (await asha.post(f"/api/v1/bench/posts/{other['id']}/remind", json={"about": "answer"})).status_code == 404
    assert (await founder.get("/api/v1/bench/posts")).status_code == 403
    assert (await asha.get("/api/v1/bench/posts/platforms")).status_code == 403
    setup = {p["key"]: p for p in (await staff.get("/api/v1/bench/posts/platforms")).json()["items"]}
    assert setup["bluesky"]["ready"] is True and setup["reddit"]["how"] == "by_hand"
    assert setup["linkedin"]["ready"] is False and setup["linkedin"]["address"].endswith("/oauth/linkedin/callback")
    assert setup["linkedin"]["settings"] == ["PX_LINKEDIN_CLIENT_ID", "PX_LINKEDIN_CLIENT_SECRET"]
    every = (await staff.get("/api/v1/bench/posts")).json()
    assert {str(bid), other["id"]} <= {i["business_id"] for i in every["items"]}

    # When there are more businesses than one page reads, it says how many, and the rest are found by name.
    # (An old one that comes first by name must not push the newest ones off the page.)
    old = await new_business(founder, name="AAA the first by name")
    async with services.db.tenant(uuid.UUID(old["id"])) as s:
        await s.execute(
            update(Business)
            .where(Business.id == uuid.UUID(old["id"]))
            .values(created_at=utcnow() - timedelta(days=900))
        )
    monkeypatch.setattr(posts_desk, "READ_AT_ONCE", 2)
    few = (await staff.get("/api/v1/bench/posts")).json()
    assert {i["business_id"] for i in few["items"]} == {str(bid), other["id"]} and few["total"] == every["total"] + 1
    named = (await staff.get("/api/v1/bench/posts", params={"q": other["name"].upper()})).json()
    assert other["id"] in {i["business_id"] for i in named["items"]} and named["total"] <= every["total"]
    assert old["id"] in {
        i["business_id"]
        for i in (await staff.get("/api/v1/bench/posts", params={"q": "aaa the first"})).json()["items"]
    }
    assert (await staff.get("/api/v1/bench/posts", params={"q": "no such % business"})).json()["total"] == 0
    assert (await asha.get("/api/v1/bench/posts", params={"q": other["name"]})).json()["total"] == 0, "only their own"


async def test_what_needs_a_person_and_posting_by_hand(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    await _accounts(founder, business, "x", "instagram")
    asks = await _write(services, founder, business, words=_words(), platforms=["x", "instagram"])
    hand = await _write(services, founder, business, words=_words(), platforms=["reddit"])
    sent = await _write(services, founder, business, words=_words(), platforms=["x"])
    await _approve(services, founder, business, sent)

    async def needs() -> dict[str, str]:
        res = await founder.get(gtm(business, "/content?needs_you=true"))
        assert res.status_code == 200, res.text
        return {i["id"]: i["state"] for i in res.json()["items"]}

    assert await needs() == {asks["id"]: "to_approve", hand["id"]: "by_hand"}
    # The same order of platforms each time, whatever the database returns first.
    assert [v["platform"] for v in (await _item(founder, business, asks["id"]))["variants"]] == ["instagram", "x"]

    # The card shows the picture it asks about.
    card = (await founder.get(f"/api/v1/b/{business['id']}/decisions/{asks['card_id']}")).json()
    drawn = next(v for v in card["preview"]["variants"] if v["platform"] == "instagram")
    assert drawn["media"][0]["url"]

    (card_id,) = hand["hand_cards"].values()
    done = await founder.post(
        f"/api/v1/b/{business['id']}/decisions/{card_id}/approve", json={"result": {"url": "javascript:alert(1)"}}
    )
    assert done.status_code == 200, done.text
    # They said it is out: it reads so at once, not "time passed", even before the worker records it.
    assert (await _item(founder, business, hand["id"]))["state"] == "published"
    await Worker(services).run_until_idle()
    after = await _item(founder, business, hand["id"])
    assert after["state"] == "published" and len(after["posts"]) == 1
    assert after["posts"][0]["url"] is None, "only a web address becomes a link"
    assert await needs() == {asks["id"]: "to_approve"}
    by_hand = (await founder.get(gtm(business, "/posts?by_hand=true"))).json()["items"]
    assert [p["content_id"] for p in by_hand] == [hand["id"]] and by_hand[0]["title"]
