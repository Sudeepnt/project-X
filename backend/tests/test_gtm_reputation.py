"""PR and reputation, podcast, events, search/AI visibility and the style guide."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from projectx.kernel.time import utcnow
from projectx.modules.gtm import media, reputation
from projectx.modules.gtm.models import ChannelAccount
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact


def gtm(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}/gtm{path}"


async def _approve(founder: Any, business: dict[str, Any], decision_id: str) -> None:
    r = await founder.post(f"/api/v1/b/{business['id']}/decisions/{decision_id}/approve", json={})
    assert r.status_code == 200, r.text


async def test_pitches_go_to_matching_beats_and_coverage_counts_enquiries(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    for name, beats in (("Priya Shah", ["small business", "fintech"]), ("Tom Reed", ["football"])):
        r = await founder.post(
            gtm(business, "/press/journalists"),
            json={"name": name, "outlet": "Daily", "email": f"{name.split()[0].lower()}@daily.example", "beats": beats},
        )
        assert r.status_code == 201
    story = await founder.post(
        gtm(business, "/press/stories"),
        json={"headline": "Small business owners save ten hours a week", "angle": "A survey of 200 fintech users."},
    )
    pitches = story.json()["pitches"]
    assert len(pitches) == 1  # only the journalist whose beat fits
    before = len(services.sent_emails)  # type: ignore[attr-defined]
    await _approve(founder, business, pitches[0]["decision_id"])
    await Worker(services).run_until_idle()
    sent = services.sent_emails[before:]  # type: ignore[attr-defined]
    assert any(m["to"] == "priya@daily.example" and "Hi Priya" in m["text"] for m in sent)
    again = await founder.post(
        gtm(business, "/press/stories"),
        json={"headline": "Another small business story", "angle": "Fintech for small business owners again."},
    )
    assert again.json()["pitches"] == []  # once a month at most

    cov = await founder.post(
        gtm(business, "/press/coverage"),
        json={
            "outlet": "Daily",
            "title": "Ten hours back",
            "url": "https://daily.example/a",
            "published_on": "2026-12-01",
        },
    )
    async with services.db.tenant(bid) as s:
        s.add(Contact(business_id=bid, email="reader@x.example", stage="lead", source=cov.json()["tracking_source"]))
    listed = (await founder.get(gtm(business, "/press/coverage"))).json()["items"]
    assert listed[0]["enquiries"] == 1


async def test_reviews_get_replies_and_happy_customers_are_asked_once(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    body = {"platform": "google", "external_id": "r1", "rating": 2, "text": "Slow delivery", "author": "Lee Park"}
    r = await founder.post(gtm(business, "/reviews"), json=body)
    assert r.status_code == 201 and r.json()["new"] is True
    assert (await founder.post(gtm(business, "/reviews"), json=body)).json()["new"] is False
    await _approve(founder, business, r.json()["decision_id"])
    await Worker(services).run_until_idle()
    out = (await founder.get(gtm(business, "/reviews"))).json()
    assert out["score_90d"] == 2.0 and out["items"][0]["reply"].startswith("Lee, we're sorry")

    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        biz.settings = {**(biz.settings or {}), "reputation": {"review_link": "https://g.page/r/review"}}
        c = Contact(business_id=bid, name="Ana", email="ana@client.example", stage="customer")
        s.add(c)
        await s.flush()
        cid = str(c.id)
    ask = await founder.post(gtm(business, "/reviews/ask"), json={"contact_id": cid, "reason": "a project"})
    assert ask.json()["asked"] is True
    before = len(services.sent_emails)  # type: ignore[attr-defined]
    await _approve(founder, business, ask.json()["decision_id"])
    await Worker(services).run_until_idle()
    mails = services.sent_emails[before:]  # type: ignore[attr-defined]
    assert any("https://g.page/r/review" in m["text"] for m in mails)
    assert (await founder.post(gtm(business, "/reviews/ask"), json={"contact_id": cid})).json()["asked"] is False


async def test_a_complaint_spike_opens_a_crisis_and_pauses_posting(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        acct = ChannelAccount(business_id=bid, platform="x", external_id="1", name="Brand")
        s.add(acct)
        await s.flush()
        aid = acct.id
    assert await reputation.watch_crisis(services, bid, utcnow()) is None  # a quiet day
    for i in range(4):
        await founder.post(
            gtm(business, "/reviews"), json={"platform": "trustpilot", "external_id": f"c{i}", "rating": 1}
        )
    crisis = await reputation.watch_crisis(services, bid, utcnow())
    assert crisis is not None and crisis.signals["reviews"] == 4 and crisis.paused_accounts == 1
    assert await reputation.watch_crisis(services, bid, utcnow()) is None  # one open crisis at a time
    async with services.db.tenant(bid) as s:
        card = await s.scalar(select(Decision).where(Decision.action_type == "gtm.pause_account"))
        assert card is not None
    if card.status == "pending":
        await _approve(founder, business, str(card.id))
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        a = await s.get(ChannelAccount, aid)
        assert a is not None and a.settings.get("paused") is True
    done = await founder.post(gtm(business, f"/crises/{crisis.id}/resolve"))
    assert done.json()["status"] == "resolved"


async def test_podcast_feed_and_event_signups(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        slug = biz.slug
    ep = await founder.post(gtm(business, "/podcast/episodes"), json={"title": "Pricing without fear", "guest": "Mo"})
    assert ep.json()["number"] == 1
    transcript = "[00:00] Chapter: Welcome\nWe talk about pricing.\n[12:30] Chapter: Raising prices\nTell people early."
    rec = await founder.post(
        gtm(business, f"/podcast/episodes/{ep.json()['id']}/record"),
        json={"audio_url": "https://cdn.example/ep1.mp3", "audio_bytes": 1000, "transcript": transcript},
    )
    assert rec.json()["status"] == "recorded"
    assert [c["title"] for c in rec.json()["chapters"]] == ["Welcome", "Raising prices"]
    assert "12:30 Raising prices" in rec.json()["notes"]
    pub = await founder.post(gtm(business, f"/podcast/episodes/{ep.json()['id']}/publish"))
    feed = await client.get(f"/api/v1/public/podcast/{slug}/feed.xml")
    assert "Pricing without fear" not in feed.text  # not until approved
    await _approve(founder, business, pub.json()["decision_id"])
    await Worker(services).run_until_idle()
    feed = await client.get(f"/api/v1/public/podcast/{slug}/feed.xml")
    assert "<title>Pricing without fear</title>" in feed.text and "ep1.mp3" in feed.text

    starts = utcnow() + timedelta(hours=20)
    ev = await founder.post(
        gtm(business, "/events"),
        json={
            "slug": "pricing-live",
            "title": "Pricing live",
            "starts_at": starts.isoformat(),
            "join_url": "https://meet.example/x",
        },
    )
    path = ev.json()["signup_path"]
    assert (await client.post(path, json={"name": "Kim", "email": "kim@a.example"})).status_code == 422  # consent
    for who in ("kim@a.example", "joe@b.example"):
        assert (await client.post(path, json={"name": "X", "email": who, "consent": True})).status_code == 200
    before = len(services.sent_emails)  # type: ignore[attr-defined]
    await media.daily(services, bid)
    await media.daily(services, bid)
    await Worker(services).run_until_idle()
    reminders = [m for m in services.sent_emails[before:] if m["subject"].startswith("Tomorrow")]  # type: ignore[attr-defined]
    assert len(reminders) == 2
    att = await founder.post(
        gtm(business, f"/events/{ev.json()['id']}/attendance"),
        json={"attended_emails": ["KIM@a.example"], "recording_url": "https://video.example/rec"},
    )
    assert att.json() == {"attended": 1, "missed": 1}
    async with services.db.tenant(bid) as s:
        kim = await s.scalar(select(Contact).where(Contact.email == "kim@a.example"))
        assert kim is not None and kim.stage == "mql"


async def test_visibility_audit_crawler_files_and_style_guide(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        slug = biz.slug
    audit = (await founder.post(gtm(business, "/visibility/audit"))).json()
    assert audit["score"] < 100
    assert any(c["check"] == "published_site" and not c["ok"] and c["fix"] for c in audit["checks"])
    robots = await client.get(f"/api/v1/public/visibility/{slug}/robots.txt")
    assert "ClaudeBot" in robots.text and "sitemap.xml" in robots.text
    llms = await client.get(f"/api/v1/public/visibility/{slug}/llms.txt")
    assert llms.text.startswith("# ")
    org = (await client.get(f"/api/v1/public/visibility/{slug}/organization.json")).json()
    assert org["@type"] == "Organization"

    assert (await founder.get(gtm(business, "/brand/style-guide"))).status_code == 404
    await founder.post(gtm(business, "/brand-book/draft"), json={"notes": "Daily news for busy readers"})
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        card = await s.scalar(select(Decision).where(Decision.action_type == "gtm.adopt_brand_book"))
        assert card is not None
    await _approve(founder, business, str(card.id))
    await Worker(services).run_until_idle()
    guide = await founder.get(gtm(business, "/brand/style-guide"))
    assert guide.status_code == 200 and "style guide" in guide.text and "## Voice" in guide.text
