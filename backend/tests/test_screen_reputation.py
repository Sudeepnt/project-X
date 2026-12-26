"""What the "your name out there" screen leans on: reviews that say what is left to do and come in pages, an answer
that is only called posted once it is on the review site, asking for a review with the reason when it can't, stories
with who they were offered to, one card per episode, events with a page to sign up on, a complaint spike that stays
over once it is over, and the words that go out shown on every card."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from projectx.kernel.time import utcnow
from projectx.modules.gtm import media, reputation
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact

NOBODY = "01a2ab41-0000-7000-8000-000000000000"


def g(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}/gtm{path}"


async def _yes(services: Services, founder: Any, business: dict[str, Any], decision_id: str, **patch: Any) -> None:
    body = {"payload_patch": patch} if patch else {}
    r = await founder.post(f"/api/v1/b/{business['id']}/decisions/{decision_id}/approve", json=body)
    assert r.status_code == 200, r.text
    await Worker(services).run_until_idle()


async def _no(founder: Any, business: dict[str, Any], decision_id: str) -> None:
    code = (await founder.get(f"/api/v1/b/{business['id']}/decisions/reasons")).json()[0]["code"]
    r = await founder.post(f"/api/v1/b/{business['id']}/decisions/{decision_id}/reject", json={"reason_code": code})
    assert r.status_code == 200, r.text


def _mail(services: Services, to: str) -> list[dict[str, Any]]:
    return [m for m in services.sent_emails if m["to"] == to]  # type: ignore[attr-defined]


async def _card(founder: Any, business: dict[str, Any], decision_id: str) -> dict[str, Any]:
    found: dict[str, Any] = (await founder.get(f"/api/v1/b/{business['id']}/decisions/{decision_id}")).json()
    return found


async def test_a_review_says_what_is_left_to_do_and_an_answer_counts_once_it_is_on_the_site(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    typed = {"platform": "google", "rating": 2, "text": "The loaf was stale.", "author": "Wren Hale"}
    first = (await founder.post(g(business, "/reviews"), json=typed)).json()
    assert first["new"] is True
    assert (await founder.post(g(business, "/reviews"), json=typed)).json() == {**first, "new": False}  # typed twice
    card = await _card(founder, business, first["decision_id"])
    assert card["preview"]["incoming"] == "The loaf was stale."  # the card shows the review and the editable answer

    one = (await founder.get(g(business, f"/reviews/{first['id']}"))).json()
    assert one["answer"] == "waiting" and one["draft"].startswith("Wren, we're sorry") and one["reviewed_at"]
    need = (await founder.get(g(business, "/reviews?show=need_you"))).json()
    assert [r["id"] for r in need["items"]] == [first["id"]] and need["numbers"]["need_you"] == 1
    assert (await founder.post(g(business, f"/reviews/{first['id']}/answer"), json={})).status_code == 409  # one card
    assert (await founder.post(g(business, f"/reviews/{first['id']}/pasted"))).status_code == 409  # nothing approved

    # Turned down, then answered in the founder's own words.
    await _no(founder, business, first["decision_id"])
    assert (await founder.get(g(business, f"/reviews/{first['id']}"))).json()["answer"] == "unanswered"
    assert (await founder.get(g(business, "/reviews?show=need_you"))).json()["items"] == []
    own = await founder.post(g(business, f"/reviews/{first['id']}/answer"), json={"text": "Come by, we owe you one."})
    assert own.json()["answer"] == "waiting" and own.json()["draft"] == "Come by, we owe you one."
    await _yes(services, founder, business, own.json()["decision_id"], text="Come by, the next loaf is on us.")
    ready = (await founder.get(g(business, f"/reviews/{first['id']}"))).json()
    assert ready["reply"] == "Come by, the next loaf is on us."
    assert ready["answer"] == "to_paste" and ready["replied_at"] is None  # no connection: it is not on the site yet
    done = (await founder.post(g(business, f"/reviews/{first['id']}/pasted"))).json()
    assert done["answer"] == "answered" and done["replied_at"]
    assert (await founder.get(g(business, f"/reviews/{NOBODY}"))).status_code == 404


async def test_reviews_come_in_pages_with_their_numbers(founder: Any, business: dict[str, Any]) -> None:
    for n, stars in enumerate((5, 4, 1)):
        await founder.post(
            g(business, "/reviews"), json={"platform": "google", "external_id": f"p{n}", "rating": stars}
        )
    page = (await founder.get(g(business, "/reviews?limit=2"))).json()
    assert [r["rating"] for r in page["items"]] == [1, 4] and page["next_cursor"]
    rest = (await founder.get(g(business, f"/reviews?limit=2&cursor={page['next_cursor']}"))).json()
    assert [r["rating"] for r in rest["items"]] == [5] and rest["next_cursor"] is None
    numbers = page["numbers"]
    assert numbers["count"] == 3 and numbers["unhappy"] == 1 and numbers["average"] == 3.33
    assert numbers["by_stars"][0] == {"stars": 5, "count": 1}
    assert [r["rating"] for r in (await founder.get(g(business, "/reviews?show=unhappy"))).json()["items"]] == [1]


async def test_asking_for_a_review_says_why_not_and_lists_who_was_asked(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        for name, email in (("Ivo Marsh", "ivo@client.example"), ("No Mail", None)):
            s.add(Contact(business_id=uuid.UUID(business["id"]), name=name, email=email, stage="customer"))
        await s.flush()
        ids = {c.name: str(c.id) for c in (await s.execute(select(Contact))).scalars()}

    async def ask(who: str) -> dict[str, Any]:
        out: dict[str, Any] = (await founder.post(g(business, "/reviews/ask"), json={"contact_id": ids[who]})).json()
        return out

    assert "Add the link" in (await ask("Ivo Marsh"))["why_not"]
    bad = await founder.patch(g(business, "/reputation/settings"), json={"review_link": "javascript:alert(1)"})
    assert bad.status_code == 422
    link = "https://reviews.example/fernbrook"
    saved = await founder.patch(g(business, "/reputation/settings"), json={"review_link": link})
    assert saved.json()["review_link"] == link
    assert "no email" in (await ask("No Mail"))["why_not"]
    asked = await ask("Ivo Marsh")
    assert asked["asked"] is True and asked["why_not"] is None
    assert link in (await _card(founder, business, asked["decision_id"]))["summary"]  # the email, on the card
    assert "last three months" in (await ask("Ivo Marsh"))["why_not"]
    listed = (await founder.get(g(business, "/reviews/asks"))).json()["items"]
    assert [(a["name"], a["status"]) for a in listed] == [("Ivo Marsh", "pending")]
    await _yes(services, founder, business, asked["decision_id"])
    assert (await founder.get(g(business, "/reviews/asks"))).json()["items"][0]["status"] == "sent"


async def test_the_settings_keep_what_they_are_not_told_to_change(founder: Any, business: dict[str, Any]) -> None:
    url = g(business, "/reputation/settings")
    who = {"name": "Mira", "role": "head baker", "story": "Mira began at a market stall.", "topics": ["sourdough"]}
    assert (await founder.patch(url, json={"founder": who})).status_code == 200
    out = (await founder.patch(url, json={"podcast": {"title": "Crumbs"}})).json()
    assert out["founder"] == who and out["podcast"]["title"] == "Crumbs" and out["review_link"] == ""
    assert (await founder.get(url)).json() == out
    bio = (await founder.get(g(business, "/speaking/bios"))).json()
    assert bio["short"].startswith("Mira is the head baker of")


async def test_stories_show_who_they_were_offered_to_and_can_be_offered_again(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    person = {"name": "Bea Lund", "outlet": "Town Post", "email": "bea@townpost.example", "beats": ["bakery"]}
    story = {"headline": "The bakery that never closes", "angle": "Bread at every hour of the night."}
    lone = (await founder.post(g(business, "/press/stories"), json=story)).json()
    assert lone["pitches"] == []  # nobody on the list yet
    added = await founder.post(g(business, "/press/journalists"), json=person)
    twice = await founder.post(g(business, "/press/journalists"), json={**person, "email": "BEA@townpost.example"})
    assert twice.status_code == 409 and "already on your list" in twice.json()["detail"]

    again = (await founder.post(g(business, f"/press/stories/{lone['id']}/pitch"))).json()
    assert again["added"] == 1 and again["pitches"][0]["status"] == "pending"
    assert (await founder.post(g(business, f"/press/stories/{lone['id']}/pitch"))).json()["added"] == 0
    card = again["pitches"][0]["decision_id"]
    assert "Hi Bea" in (await _card(founder, business, card))["summary"]
    await _yes(services, founder, business, card, body="Hi Bea, coffee and a tour?")
    assert _mail(services, "bea@townpost.example")[0]["text"].startswith("Hi Bea, coffee")
    listed = (await founder.get(g(business, "/press/stories"))).json()["items"]
    pitch = listed[0]["pitches"][0]
    assert (pitch["journalist"], pitch["outlet"], pitch["status"]) == ("Bea Lund", "Town Post", "sent")

    url = g(business, f"/press/journalists/{added.json()['id']}")
    quiet = (await founder.patch(url, json={"do_not_pitch": True, "beats": ["bread"]})).json()
    assert quiet["do_not_pitch"] is True and quiet["beats"] == ["bread"] and quiet["name"] == "Bea Lund"
    find = await founder.get(g(business, f"/reputation/find/{pitch['id']}"))
    assert find.json() == {"kind": "story", "id": lone["id"]}  # a pitch opens its story
    assert (await founder.get(g(business, f"/reputation/find/{NOBODY}"))).status_code == 404


async def test_a_talk_takes_its_day_when_it_is_accepted(founder: Any, business: dict[str, Any]) -> None:
    made = (await founder.post(g(business, "/speaking/talks"), json={"event": "Bakers' Day"})).json()
    day = (utcnow() + timedelta(days=40)).date().isoformat()
    url = g(business, f"/speaking/talks/{made['id']}/status")
    said = (await founder.post(url, json={"status": "accepted", "event_date": day})).json()
    assert said["status"] == "accepted" and said["event_date"] == day
    assert (await founder.post(url, json={"status": "given"})).json()["event_date"] == day


async def test_an_episode_is_asked_about_once_and_can_go_back_on_the_feed(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    ep = (await founder.post(g(business, "/podcast/episodes"), json={"title": "Why crust matters"})).json()
    at = g(business, f"/podcast/episodes/{ep['id']}")
    heard = {"audio_url": "https://cdn.example/crust.mp3", "duration_s": 600, "transcript": "We talk about crust."}
    assert (await founder.post(f"{at}/record", json=heard)).json()["audio_url"] == heard["audio_url"]
    asked = (await founder.post(f"{at}/publish")).json()
    assert asked["decision_status"] == "pending"
    assert (await founder.post(f"{at}/publish")).json()["decision_id"] == asked["decision_id"]  # one card, not two
    assert "crust" in (await _card(founder, business, asked["decision_id"]))["summary"]
    await _yes(services, founder, business, asked["decision_id"])
    listed = (await founder.get(g(business, "/podcast/episodes"))).json()
    assert listed["items"][0]["status"] == "published" and listed["feed_url"].endswith("/feed.xml")
    undo = await founder.post(f"/api/v1/b/{business['id']}/decisions/{asked['decision_id']}/undo")
    assert undo.status_code == 200, undo.text
    await Worker(services).run_until_idle()
    assert (await founder.get(g(business, "/podcast/episodes"))).json()["items"][0]["status"] == "pulled"
    assert (await founder.post(f"{at}/publish")).json()["decision_status"] == "pending"


async def test_an_event_has_a_page_to_sign_up_on_and_a_list_of_who_did(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        biz.timezone = "Asia/Tokyo"
        slug = biz.slug
    starts = (utcnow() + timedelta(days=9)).replace(hour=1, minute=0, second=0, microsecond=0)
    body = {"slug": "bread-class", "title": "Bread class", "starts_at": starts.isoformat(), "capacity": 1}
    ev = (await founder.post(g(business, "/events"), json={**body, "join_url": "https://meet.example/bread"})).json()
    assert ev["signup_url"].endswith(f"/event/{slug}/bread-class") and ev["registered"] == 0
    again = await founder.post(g(business, "/events"), json=body)
    assert again.status_code == 409 and "already has this address" in again.json()["detail"]

    page = (await client.get(ev["signup_path"])).json()
    assert page["title"] == "Bread class" and page["state"] == "open"
    assert "meet.example" not in str(page)  # the link to join is for people who signed up
    signed = await client.post(ev["signup_path"], json={"name": "Una", "email": "una@a.example", "consent": True})
    assert signed.status_code == 200
    await Worker(services).run_until_idle()
    mail = _mail(services, "una@a.example")[0]["text"]
    assert "at 10:00 (Asia/Tokyo time)" in mail and "https://meet.example/bread" in mail
    assert (await client.get(ev["signup_path"])).json()["state"] == "full"
    assert (await client.get(ev["signup_path"] + "-nope")).status_code == 404

    at = g(business, f"/events/{ev['id']}")
    past = await founder.patch(at, json={"starts_at": "2020-01-01T10:00:00Z"})
    assert past.status_code == 409
    moved = (await founder.patch(at, json={"join_url": "https://meet.example/new", "capacity": None})).json()
    assert moved["where"] == "https://meet.example/new" and moved["capacity"] is None
    assert [(p["email"], p["attended"]) for p in moved["guests"]] == [("una@a.example", None)]

    over = {"attended_emails": [], "recording_url": "https://video.example/bread"}
    for _ in range(2):  # saved twice, emailed once
        assert (await founder.post(f"{at}/attendance", json=over)).json() == {"attended": 0, "missed": 1}
    await Worker(services).run_until_idle()
    assert len([m for m in _mail(services, "una@a.example") if "video.example" in m["text"]]) == 1
    assert (await founder.patch(at, json={"title": "Too late"})).status_code == 409
    listed = (await founder.get(g(business, "/events"))).json()["items"][0]
    assert (listed["registered"], listed["attended"], listed["status"]) == (1, 0, "done")


async def test_a_spike_that_was_called_over_does_not_open_again(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    for n in range(3):
        await founder.post(g(business, "/reviews"), json={"platform": "google", "external_id": f"s{n}", "rating": 1})
    crisis = await reputation.watch_crisis(services, bid, utcnow())
    assert crisis is not None
    async with services.db.tenant(bid) as s:
        note = await s.scalar(select(Notification).where(Notification.kind == "gtm.crisis"))
        assert note is not None and note.body == "3 unhappy reviews in the last day."
        assert (note.subject_kind, note.subject_id) == ("crisis", crisis.id)
        bad = await s.scalar(select(Notification).where(Notification.kind == "gtm.bad_review").limit(1))
        assert bad is not None and bad.subject_kind == "review"
    assert (await founder.get(g(business, f"/reputation/find/{crisis.id}"))).json()["kind"] == "crisis"
    over = (await founder.post(g(business, f"/crises/{crisis.id}/resolve"))).json()
    assert over["status"] == "resolved" and over["resolved_at"]
    assert await reputation.watch_crisis(services, bid, utcnow()) is None  # the same complaints, already dealt with


async def test_the_style_guide_reads_on_a_screen_and_as_a_file(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    assert (await founder.get(g(business, "/brand/style-guide?as=json"))).status_code == 404
    await founder.post(g(business, "/brand-book/draft"), json={"notes": "Honest bread, baked daily"})
    await Worker(services).run_until_idle()
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        card = await s.scalar(select(Decision).where(Decision.action_type == "gtm.adopt_brand_book"))
        assert card is not None
    await _yes(services, founder, business, str(card.id))
    screen = (await founder.get(g(business, "/brand/style-guide?as=json"))).json()
    plain = await founder.get(g(business, "/brand/style-guide"))
    assert screen["text"] == plain.text and screen["version"] >= 1
    files = (await founder.get(g(business, "/visibility"))).json()["files"]
    assert files["summary"].endswith("/llms.txt")


async def test_where_an_event_is_reads_right() -> None:
    ev = media.MarketingEvent(kind="in_person", join_url="12 Mill Lane", starts_at=utcnow())
    assert media.where_words(ev) == "Where: 12 Mill Lane"
    ev.kind = "webinar"
    assert media.where_words(ev) == "Join here: 12 Mill Lane"


def test_an_answer_reads_well_when_the_site_hides_the_name() -> None:
    from types import SimpleNamespace
    from typing import Any, cast

    from projectx.modules.gtm.reputation import draft_reply

    shop = cast(Any, SimpleNamespace(name="Larkfield Bakery"))
    for rating, start in ((5, "Thank you! "), (3, "Thanks for the honest review. We'd"), (1, "We're sorry")):
        assert draft_reply(shop, cast(Any, SimpleNamespace(author="", rating=rating))).startswith(start)
    named = draft_reply(shop, cast(Any, SimpleNamespace(author="Ola Berg", rating=1)))
    assert named.startswith("Ola, we're sorry")


async def test_work_kept_by_hand_counts_once_a_person_says_it_is_done(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    root = f"/api/v1/b/{business['id']}"
    for action in ("gtm.publish_episode", "gtm.reply_review", "gtm.send_pitch", "gtm.ask_for_review"):
        r = await founder.put(f"{root}/autonomy/{action}", json={"level": "draft"})
        assert r.status_code == 200, (action, r.text)
    bid = uuid.UUID(business["id"])
    # an episode: a person's word puts it on the feed, and takes it off
    ep = (await founder.post(g(business, "/podcast/episodes"), json={"title": "Rye at dawn"})).json()
    at = g(business, f"/podcast/episodes/{ep['id']}")
    assert (await founder.post(f"{at}/take-off")).status_code == 409
    await founder.post(f"{at}/record", json={"audio_url": "https://files.example/rye.mp3"})
    card = (await founder.post(f"{at}/publish")).json()["decision_id"]
    await _yes(services, founder, business, card)
    listed = (await founder.get(g(business, "/podcast/episodes"))).json()["items"][0]
    assert listed["status"] == "published" and listed["published_at"]
    assert (await founder.post(f"{at}/take-off")).json()["status"] == "pulled"
    # a review
    typed = {"platform": "google", "rating": 5, "text": "Best rye in town", "author": "Ola Berg"}
    got = (await founder.post(g(business, "/reviews"), json=typed)).json()
    seen = (await founder.get(g(business, f"/reviews/{got['id']}"))).json()
    assert seen["answer"] == "by_hand" and seen["draft"].startswith("Thank you, Ola")
    await _yes(services, founder, business, got["decision_id"])
    seen = (await founder.get(g(business, f"/reviews/{got['id']}"))).json()
    assert seen["answer"] == "answered" and seen["reply"].startswith("Thank you, Ola")
    # a pitch
    who = {"name": "Nora Vale", "outlet": "Harbour Gazette", "email": "nora@harbour.example", "beats": ["rye"]}
    await founder.post(g(business, "/press/journalists"), json=who)
    news = {"headline": "Rye is back", "angle": "Forty people queued on day one.", "keywords": ["rye"]}
    await founder.post(g(business, "/press/stories"), json=news)
    pitch = (await founder.get(g(business, "/press/stories"))).json()["items"][0]["pitches"][0]
    assert (pitch["status"], pitch["email"]) == ("by_hand", "nora@harbour.example")
    await _yes(services, founder, business, pitch["decision_id"])
    assert (await founder.get(g(business, "/press/stories"))).json()["items"][0]["pitches"][0]["status"] == "sent"
    assert (await founder.get(g(business, "/press/journalists"))).json()["items"][0]["last_pitched_at"]
    assert _mail(services, "nora@harbour.example") == []  # they wrote it themselves: we send nothing
    # asking for a review
    await founder.patch(g(business, "/reputation/settings"), json={"review_link": "https://reviews.example/r"})
    async with services.db.tenant(bid) as s:
        c = Contact(business_id=bid, name="Wren Hale", email="wren@guest.example", stage="customer")
        s.add(c)
        await s.flush()
        cid = str(c.id)
    ask = (await founder.post(g(business, "/reviews/ask"), json={"contact_id": cid})).json()
    assert ask["asked"], ask
    await _yes(services, founder, business, ask["decision_id"])
    assert (await founder.get(g(business, "/reviews/asks"))).json()["items"][0]["status"] == "sent"
    assert _mail(services, "wren@guest.example") == []
