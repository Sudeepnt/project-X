"""Pictures, carousels, documents and short videos made for posts, and what happens when one can't be made."""

from __future__ import annotations

import io
import uuid
from typing import Any

import pytest
from PIL import Image
from sqlalchemy import select, text

from projectx.kernel.errors import ValidationFailed
from projectx.modules.gtm.content import visuals
from projectx.modules.gtm.content.visuals import (
    INK,
    PAPER,
    Look,
    Slide,
    clean,
    contrast,
    cover_colours,
    draw_slide,
    readable,
)
from projectx.modules.gtm.models import Asset, ContentItem, ContentVariant
from projectx.modules.gtm.platforms import FORMAT_FOR_MIX, without_media
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.worker import Worker

LOOK = Look("Harbour & Finch", (0, 113, 227))
SLIDES = [Slide("Five things about sourdough"), Slide("Feed it", "Twice a day in summer."), Slide("Save this")]
needs_ffmpeg = pytest.mark.skipif(visuals.ffmpeg_path() is None, reason="ffmpeg isn't installed here")


@pytest.mark.parametrize("colour", ["#0071e3", "#ffd400", "#f3c9d3", "#777777", "#000000", "#ffffff", "nonsense"])
def test_words_are_readable_on_any_brand_colour(colour: str) -> None:
    rgb = visuals._rgb(colour)
    assert contrast(*cover_colours(rgb)) >= 4.5
    assert contrast(readable(rgb, PAPER), PAPER) >= 4.5


@pytest.mark.parametrize("size", sorted(set(visuals.SIZES.values())))
def test_long_and_short_words_stay_inside_the_picture(size: tuple[int, int]) -> None:
    margin = round(size[0] * 0.085)
    for slide in (Slide("Hi"), Slide("word " * 120, "more " * 200), Slide("Donaudampfschifffahrtsgesellschaft " * 3)):
        image = draw_slide(slide, LOOK, size, index=1, count=3)
        assert image.size == size
        edge = image.crop((size[0] - margin + 4, 0, size[0], size[1]))
        assert edge.getcolors() == [(edge.width * edge.height, PAPER)], "nothing runs into the margin"
        assert INK in {c for _, c in image.getcolors(1_000_000) or []}


def test_words_are_cleaned_and_unknown_scripts_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    assert clean("Big news 🎉 https://example.com/x #bakery\n\n now") == "Big news now"
    monkeypatch.setattr(visuals, "_noto", lambda script, bold: None)
    with pytest.raises(ValidationFailed, match="font"):
        draw_slide(Slide("नमस्ते"), LOOK, (1080, 1350))


def test_slides_come_from_the_plan_or_from_the_post() -> None:
    assert visuals.slides_for("feed_image", title="T", text="x", slides=SLIDES) == SLIDES[:1]
    cut = visuals.slides_for("carousel", title="Title", text="First point.\n\nSecond point. #tag", parts=["Third"])
    assert [s.heading for s in cut] == ["Title", "First point.", "Second point.", "Third"]
    with pytest.raises(ValidationFailed):
        visuals.slides_for("carousel", title="", text="🎉")


async def test_files_for_each_format(services: Services, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    carousel = await visuals.make(services, bid, LOOK, "carousel", SLIDES)
    again = await visuals.make(services, bid, LOOK, "carousel", SLIDES)
    assert [m["key"] for m in carousel] == [m["key"] for m in again] and len({m["key"] for m in carousel}) == 3
    data, mime = await services.blobs.get(carousel[1]["key"])
    assert mime == "image/png" and Image.open(io.BytesIO(data)).size == (1080, 1350)
    assert carousel[1]["alt_text"] == "Feed it. Twice a day in summer"
    [document] = await visuals.make(services, bid, LOOK, "doc_carousel", SLIDES)
    data, _ = await services.blobs.get(document["key"])
    assert data.startswith(b"%PDF-") and document["kind"] == "document"


@needs_ffmpeg
async def test_a_short_video(services: Services, business: dict[str, Any]) -> None:
    [video] = await visuals.make(services, uuid.UUID(business["id"]), LOOK, "vertical_video", SLIDES)
    data, mime = await services.blobs.get(video["key"])
    assert mime == "video/mp4" and data[4:8] == b"ftyp" and video["duration_s"] == 9.7


# ------------------------------------------------------------------ in the pipeline


async def _idea(services: Services, bid: uuid.UUID, formats: dict[str, str]) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        item = ContentItem(
            business_id=bid,
            title="Sourdough",
            body="",
            core_idea="",
            status="idea",
            intent="value",
            source_ref={"formats": formats, "mix_kind": "image", "theme_name": "Sourdough"},
        )
        s.add(item)
        await s.flush()
        await enqueue(s, "gtm.generate_content", {"content_id": str(item.id)}, business_id=bid)
        return item.id


async def _work(services: Services) -> None:
    for _ in range(4):
        async with services.db.session() as s:
            await s.execute(text("UPDATE jobs SET run_at = now() WHERE status = 'queued' AND kind LIKE 'gtm.%'"))
        if await Worker(services).run_until_idle() == 0:
            return


async def _variants(services: Services, bid: uuid.UUID, item_id: uuid.UUID) -> dict[str, ContentVariant]:
    async with services.db.tenant(bid) as s:
        rows = (await s.execute(select(ContentVariant).where(ContentVariant.content_id == item_id))).scalars().all()
    return {v.platform: v for v in rows}


async def _cards(services: Services, bid: uuid.UUID, action: str) -> list[Decision]:
    async with services.db.tenant(bid) as s:
        rows = await s.execute(select(Decision).where(Decision.action_type == action, Decision.status == "pending"))
        return list(rows.scalars().all())


async def test_every_post_that_needs_a_picture_has_one(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    for platform in ("instagram", "facebook", "linkedin"):
        await founder.post(f"/api/v1/b/{bid}/gtm/channels/practice", json={"platform": platform, "followers": 100})
    item_id = await _idea(
        services, bid, {"instagram": "carousel", "facebook": "feed_image", "linkedin": "doc_carousel"}
    )
    await _work(services)
    made = await _variants(services, bid, item_id)
    assert len(made["instagram"].media) >= 2 and len(made["facebook"].media) == 1
    assert made["linkedin"].media[0]["kind"] == "document"
    async with services.db.tenant(bid) as s:
        library = {a.storage_key for a in (await s.execute(select(Asset))).scalars()}
    assert library == {m["key"] for v in made.values() for m in v.media}
    [card] = await _cards(services, bid, "gtm.publish_post")
    shown = {v["platform"]: v["media"] for v in card.preview["variants"]}
    assert shown["facebook"][0]["words"], "the person approving sees what is on the picture"


async def test_no_video_tool_means_text_or_a_person_never_a_broken_post(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(visuals, "ffmpeg_path", lambda: None)
    bid = uuid.UUID(business["id"])
    base = f"/api/v1/b/{bid}/gtm"
    for platform in ("tiktok", "linkedin"):
        await founder.post(f"{base}/channels/practice", json={"platform": platform, "followers": 100})
    item_id = await _idea(services, bid, {"tiktok": "vertical_video", "linkedin": "vertical_video"})
    await _work(services)
    made = await _variants(services, bid, item_id)
    assert made["linkedin"].format == "text_post", "LinkedIn takes the words alone"
    assert made["tiktok"].status == "needs_media"
    [card] = await _cards(services, bid, "gtm.publish_post")
    assert [v["platform"] for v in card.preview["variants"]] == ["linkedin"]
    [by_hand] = await _cards(services, bid, "gtm.publish_manual")
    assert "Attach one" in by_hand.summary

    media = [{"url": "https://cdn.example.com/v.mp4", "kind": "video"}]
    res = await founder.patch(f"{base}/variants/{made['tiktok'].id}", json={"media": media})
    assert res.status_code == 200, res.text
    assert await _cards(services, bid, "gtm.publish_manual") == []
    cards = await _cards(services, bid, "gtm.publish_post")
    assert sorted(v["platform"] for c in cards for v in c.preview["variants"]) == ["linkedin", "tiktok"]


async def test_changing_the_words_on_a_picture(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    item_id = await _idea(services, bid, {"facebook": "feed_image", "telegram": "channel_post"})
    await _work(services)
    made = await _variants(services, bid, item_id)
    url = f"/api/v1/b/{bid}/gtm/variants/{made['facebook'].id}/picture"
    res = await founder.post(url, json={"slides": [{"heading": "Fresh at 7"}]})
    assert res.status_code == 200, res.text
    [picture] = res.json()["media"]
    assert picture["words"] == "Fresh at 7" and picture["url"].startswith("http")
    res = await founder.post(f"/api/v1/b/{bid}/gtm/variants/{made['telegram'].id}/picture", json={})
    assert res.status_code == 422


def test_every_planned_format_can_be_made_or_falls_back() -> None:
    from projectx.modules.gtm.content.checks import MEDIA_FORMATS

    for table in FORMAT_FOR_MIX.values():
        for platform, fmt in table.items():
            assert fmt not in MEDIA_FORMATS or fmt in visuals.SIZES or without_media(platform)
