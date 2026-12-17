"""Every platform adapter against strict fakes that answer the way the platform's documentation says.

What matters here: media is really sent, nothing is posted twice after a crash or a timeout, and dead logins and
retired versions are told apart from refused posts."""

from __future__ import annotations

import io
import json
import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
import respx
from PIL import Image
from sqlalchemy import select, text

from projectx.kernel.time import utcnow
from projectx.modules.gtm.channels import accounts as acc
from projectx.modules.gtm.channels.adapters.base import (
    AccountInfo,
    AdapterContext,
    AdapterError,
    AuthExpired,
    OutcomeUnknown,
    PlatformRejected,
    PublishRequest,
    raise_for_status,
    split_text,
)
from projectx.modules.gtm.channels.adapters.bluesky import BlueskyAdapter, facets, new_key
from projectx.modules.gtm.channels.adapters.linkedin import LinkedInAdapter, little_text
from projectx.modules.gtm.channels.adapters.messaging import DiscordAdapter, TelegramAdapter
from projectx.modules.gtm.channels.adapters.meta import FacebookPageAdapter, InstagramAdapter, ThreadsAdapter
from projectx.modules.gtm.channels.adapters.others import PinterestAdapter, TikTokAdapter, YouTubeAdapter
from projectx.modules.gtm.channels.adapters.x import XAdapter
from projectx.modules.gtm.content.images import fit
from projectx.modules.gtm.models import ChannelAccount, ContentItem, ContentVariant, Post
from projectx.modules.gtm.platforms import text_length
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification

G = "https://graph.facebook.com/v27.0"
T = "https://graph.threads.com/v1.0"
LI = "https://api.linkedin.com/rest"
IMG = {"url": "https://cdn.example.com/a.jpg", "kind": "image", "alt_text": "A cafe"}
IMG2 = {"url": "https://cdn.example.com/b.jpg", "kind": "image"}
VID = {"url": "https://cdn.example.com/v.mp4", "kind": "video"}


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_: float) -> None:
        return None

    for module in ("meta", "linkedin", "x", "others"):
        monkeypatch.setattr(f"projectx.modules.gtm.channels.adapters.{module}.asyncio.sleep", instant)


def ctx(http: httpx.AsyncClient, size: int = 10, **kw: Any) -> AdapterContext:
    async def load(m: dict[str, Any]) -> tuple[bytes, str]:
        kinds = {"video": "video/mp4", "document": "application/pdf"}
        return b"x" * size, kinds.get(m["kind"], "image/jpeg")

    return AdapterContext(
        http=http,
        credentials=kw.get("credentials", {"access_token": "t", "page_access_token": "pt"}),
        account_external_id=kw.get("account", "acct"),
        settings={"graph_version": "v27.0", "api_version": "202611", **kw.get("settings", {})},
        business_id="b",
        load=load,
        progress=kw.get("progress", {}),
    )


def form(call: Any) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(call.request.content.decode()).items()}


# ------------------------------------------------------------------ X


@respx.mock
async def test_x_uploads_pictures_and_resumes_a_thread_where_it_stopped() -> None:
    api = "https://api.x.com/2"
    respx.post(f"{api}/media/upload/initialize").mock(return_value=httpx.Response(200, json={"data": {"id": "m1"}}))
    append = respx.post(f"{api}/media/upload/m1/append").mock(return_value=httpx.Response(200, json={}))
    respx.post(f"{api}/media/upload/m1/finalize").mock(return_value=httpx.Response(200, json={"data": {"id": "m1"}}))
    respx.post(f"{api}/media/metadata").mock(return_value=httpx.Response(200, json={}))
    tweets = respx.post(f"{api}/tweets").mock(
        side_effect=[
            httpx.Response(201, json={"data": {"id": "1"}}),
            httpx.Response(503, json={"title": "busy"}),
            httpx.Response(201, json={"data": {"id": "2"}}),
        ]
    )
    req = PublishRequest(platform="x", format="thread", text="Hook", thread=["Part 2"], media=[IMG])
    async with httpx.AsyncClient() as http:
        c = ctx(http)
        with pytest.raises(AdapterError) as err:
            await XAdapter().publish(c, req)
        assert err.value.retryable
        result = await XAdapter().publish(c, req)  # the retry
    assert result.external_id == "1"
    bodies = [json.loads(x.request.content) for x in tweets.calls]
    assert [b["text"] for b in bodies] == ["Hook", "Part 2", "Part 2"], "the first part is never posted again"
    assert bodies[0]["media"] == {"media_ids": ["m1"]}
    assert bodies[2]["reply"] == {"in_reply_to_tweet_id": "1"}
    assert append.call_count == 1, "the picture isn't uploaded twice"


@respx.mock
async def test_x_looks_before_sending_again_when_the_answer_was_lost() -> None:
    api = "https://api.x.com/2"
    post = respx.post(f"{api}/tweets").mock(side_effect=httpx.ReadTimeout("slow"))
    respx.get(f"{api}/users/acct/tweets").mock(
        return_value=httpx.Response(200, json={"data": [{"id": "77", "text": "Big news https://t.co/abc"}]})
    )
    req = PublishRequest(platform="x", format="text_post", text="Big news https://example.com/story")
    async with httpx.AsyncClient() as http:
        c = ctx(http)
        with pytest.raises(AdapterError) as err:
            await XAdapter().publish(c, req)
        assert err.value.retryable, "X can be asked, so the job may look again"
        result = await XAdapter().publish(c, req)
    assert result.external_id == "77" and post.call_count == 1


def test_x_counts_links_and_emoji_its_own_way() -> None:
    assert text_length("x", "a " + "https://example.com/" + "p" * 200) == 25
    assert text_length("x", "😀") == 2 and text_length("threads", "😀") == 1


# ------------------------------------------------------------------ LinkedIn


def test_linkedin_text_is_escaped_but_hashtags_survive() -> None:
    assert little_text("Costs (2026) up_10% [see] #growth a#b # 1") == (
        r"Costs \(2026\) up\_10% \[see\] #growth a\#b \# 1"
    )


@respx.mock
async def test_linkedin_document_carousel_images_and_version() -> None:
    def opened(kind: str) -> httpx.Response:
        return httpx.Response(
            200, json={"value": {"uploadUrl": f"https://up.linkedin.com/{kind}", kind: f"urn:li:{kind}:1"}}
        )

    docs = respx.post(f"{LI}/documents?action=initializeUpload").mock(return_value=opened("document"))
    respx.post(f"{LI}/images?action=initializeUpload").mock(return_value=opened("image"))
    put = respx.put(url__startswith="https://up.linkedin.com/").mock(return_value=httpx.Response(201))
    respx.get(url__startswith=f"{LI}/documents/").mock(return_value=httpx.Response(200, json={"status": "AVAILABLE"}))
    respx.get(url__startswith=f"{LI}/images/").mock(return_value=httpx.Response(403, json={}))
    posts = respx.post(f"{LI}/posts").mock(return_value=httpx.Response(201, headers={"x-restli-id": "urn:li:share:9"}))
    pdf = {"url": "https://cdn.example.com/a.pdf", "kind": "document"}
    page = {"organization_urn": "urn:li:organization:5"}
    async with httpx.AsyncClient() as http:
        req = PublishRequest(
            platform="linkedin", format="doc_carousel", text="Five (5) tips", title="Tips", media=[pdf]
        )
        result = await LinkedInAdapter().publish(ctx(http, settings=page), req)
        two = PublishRequest(platform="linkedin", format="feed_image", text="Two", media=[IMG, IMG2])
        await LinkedInAdapter().publish(ctx(http), two)
    assert result.external_id == "urn:li:share:9"
    assert json.loads(docs.calls[0].request.content)["initializeUploadRequest"]["owner"] == "urn:li:organization:5"
    first, second = (json.loads(x.request.content) for x in posts.calls)
    assert first["content"] == {"media": {"title": "Tips", "id": "urn:li:document:1"}}
    assert first["commentary"] == r"Five \(5\) tips" and first["author"] == "urn:li:organization:5"
    assert len(second["content"]["multiImage"]["images"]) == 2 and second["author"] == "urn:li:person:acct"
    assert posts.calls[0].request.headers["LinkedIn-Version"] == "202611"
    assert put.call_count == 3


@respx.mock
async def test_linkedin_video_parts_and_unknown_outcome() -> None:
    size = 5 * 1024 * 1024
    first = 4 * 1024 * 1024
    respx.post(f"{LI}/videos?action=initializeUpload").mock(
        return_value=httpx.Response(
            200,
            json={
                "value": {
                    "video": "urn:li:video:1",
                    "uploadToken": "",
                    "uploadInstructions": [
                        {"uploadUrl": "https://up.linkedin.com/1", "firstByte": 0, "lastByte": first - 1},
                        {"uploadUrl": "https://up.linkedin.com/2", "firstByte": first, "lastByte": size - 1},
                    ],
                }
            },
        )
    )
    one = respx.put("https://up.linkedin.com/1").mock(return_value=httpx.Response(200, headers={"etag": '"e1"'}))
    two = respx.put("https://up.linkedin.com/2").mock(return_value=httpx.Response(200, headers={"etag": "e2"}))
    final = respx.post(f"{LI}/videos?action=finalizeUpload").mock(return_value=httpx.Response(200))
    respx.get(url__startswith=f"{LI}/videos/").mock(return_value=httpx.Response(200, json={"status": "AVAILABLE"}))
    post = respx.post(f"{LI}/posts").mock(side_effect=httpx.ReadTimeout("slow"))
    async with httpx.AsyncClient() as http:
        c = ctx(http, size=size)
        req = PublishRequest(platform="linkedin", format="vertical_video", text="Watch", media=[VID])
        with pytest.raises(OutcomeUnknown):
            await LinkedInAdapter().publish(c, req)
        with pytest.raises(OutcomeUnknown):  # LinkedIn can't be asked, so it is never sent blindly again
            await LinkedInAdapter().publish(c, req)
    assert post.call_count == 1
    assert len(one.calls[0].request.content) == first and len(two.calls[0].request.content) == size - first
    assert json.loads(final.calls[0].request.content)["finalizeUploadRequest"]["uploadedPartIds"] == ["e1", "e2"]


@respx.mock
async def test_linkedin_reading_back_is_not_allowed_for_most_apps() -> None:
    respx.get(url__startswith=f"{LI}/posts/").mock(
        side_effect=[httpx.Response(403, json={}), httpx.Response(404, json={}), httpx.Response(200, json={})]
    )
    async with httpx.AsyncClient() as http:
        checks = [await LinkedInAdapter().verify(ctx(http), "urn:li:share:1") for _ in range(3)]
    assert checks == [None, False, True]


# ------------------------------------------------------------------ Meta


@respx.mock
async def test_facebook_link_album_and_reel() -> None:
    feed = respx.post(f"{G}/acct/feed").mock(return_value=httpx.Response(200, json={"id": "acct_1"}))
    respx.post(f"{G}/acct/photos").mock(
        side_effect=[httpx.Response(200, json={"id": "p1"}), httpx.Response(200, json={"id": "p2"})]
    )
    reels = respx.post(f"{G}/acct/video_reels").mock(
        side_effect=[httpx.Response(200, json={"video_id": "v9"}), httpx.Response(200, json={"success": True})]
    )
    upload = respx.post("https://rupload.facebook.com/video-upload/v27.0/v9").mock(
        return_value=httpx.Response(200, json={"success": True})
    )
    respx.get(f"{G}/v9").mock(
        side_effect=[
            httpx.Response(200, json={"status": {"video_status": "processing"}}),
            httpx.Response(200, json={"status": {"video_status": "ready"}}),
        ]
    )
    async with httpx.AsyncClient() as http:
        fb = FacebookPageAdapter()
        await fb.publish(
            ctx(http), PublishRequest(platform="facebook", format="link_post", text="Read https://example.com/a.")
        )
        await fb.publish(
            ctx(http), PublishRequest(platform="facebook", format="carousel", text="Two", media=[IMG, IMG2])
        )
        reel = await fb.publish(
            ctx(http), PublishRequest(platform="facebook", format="vertical_video", text="Clip", media=[VID])
        )
    assert form(feed.calls[0])["link"] == "https://example.com/a"
    assert json.loads(form(feed.calls[1])["attached_media[1]"]) == {"media_fbid": "p2"}
    assert upload.calls[0].request.headers["file_url"] == VID["url"]
    assert form(reels.calls[1])["video_state"] == "PUBLISHED" and reel.external_id == "v9"


@respx.mock
async def test_instagram_carousel_survives_a_crash_between_steps() -> None:
    media = respx.post(f"{G}/acct/media").mock(
        side_effect=[httpx.Response(200, json={"id": i}) for i in ("c1", "c2", "parent")]
    )
    for cid in ("c1", "c2", "parent"):
        respx.get(f"{G}/{cid}").mock(return_value=httpx.Response(200, json={"status_code": "FINISHED"}))
    publish = respx.post(f"{G}/acct/media_publish").mock(side_effect=httpx.ReadTimeout("lost"))
    req = PublishRequest(platform="instagram", format="carousel", text="Swipe", media=[IMG, IMG2])
    async with httpx.AsyncClient() as http:
        c = ctx(http)
        with pytest.raises(AdapterError):
            await InstagramAdapter().publish(c, req)
        respx.get(f"{G}/parent").mock(return_value=httpx.Response(200, json={"status_code": "PUBLISHED"}))
        respx.get(f"{G}/acct/media").mock(return_value=httpx.Response(200, json={"data": [{"id": "live1"}]}))
        respx.get(f"{G}/live1").mock(return_value=httpx.Response(200, json={"permalink": "https://instagram.com/p/1"}))
        result = await InstagramAdapter().publish(c, req)
    assert result.external_id == "live1" and publish.call_count == 1 and media.call_count == 3
    assert form(media.calls[0])["alt_text"] == "A cafe" and "caption" not in form(media.calls[0])


@respx.mock
async def test_threads_video_waits_until_ready_and_replies_follow() -> None:
    made = respx.post(f"{T}/acct/threads").mock(
        side_effect=[httpx.Response(200, json={"id": "c1"}), httpx.Response(200, json={"id": "c2"})]
    )
    respx.get(f"{T}/c1").mock(
        side_effect=[
            httpx.Response(200, json={"status": "IN_PROGRESS"}),
            httpx.Response(200, json={"status": "FINISHED"}),
        ]
    )
    respx.get(f"{T}/c2").mock(return_value=httpx.Response(200, json={"status": "FINISHED"}))
    respx.post(f"{T}/acct/threads_publish").mock(
        side_effect=[httpx.Response(200, json={"id": "t1"}), httpx.Response(200, json={"id": "t2"})]
    )
    respx.get(f"{T}/t1").mock(return_value=httpx.Response(200, json={"permalink": "https://threads.com/@a/post/1"}))
    async with httpx.AsyncClient() as http:
        result = await ThreadsAdapter().publish(
            ctx(http), PublishRequest(platform="threads", format="thread", text="A", thread=["B"], media=[VID])
        )
    assert result.external_id == "t1"
    assert form(made.calls[0])["media_type"] == "VIDEO" and form(made.calls[1])["reply_to_id"] == "t1"


def test_meta_errors_are_told_apart() -> None:
    def answer(status: int, code: int, **extra: Any) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": "m", "code": code, **extra}})

    with pytest.raises(AuthExpired):  # Meta says "bad token" with a 400
        raise_for_status(answer(400, 190), "Facebook")
    with pytest.raises(AdapterError) as slow:
        raise_for_status(answer(400, 4), "Facebook")
    assert slow.value.retryable and slow.value.retry_after
    with pytest.raises(AdapterError) as busy:
        raise_for_status(answer(400, 2, is_transient=True), "Facebook")
    assert busy.value.retryable
    with pytest.raises(PlatformRejected):
        raise_for_status(answer(400, 100), "Facebook")
    with pytest.raises(PlatformRejected, match="retired"):
        raise_for_status(httpx.Response(426, json={"code": "NONEXISTENT_VERSION"}), "LinkedIn")


async def test_private_addresses_are_explained_not_sent() -> None:
    local = {"url": "http://localhost:8010/files/a.jpg", "kind": "image"}
    async with httpx.AsyncClient() as http:
        with pytest.raises(PlatformRejected, match="PX_BASE_URL"):
            await InstagramAdapter().publish(
                ctx(http), PublishRequest(platform="instagram", format="feed_image", text="Hi", media=[local])
            )


# ------------------------------------------------------------------ Bluesky


def test_bluesky_marks_links_and_tags_by_bytes() -> None:
    body = "Café ☕ https://example.com/a, #Coffee"
    link, tag = facets(body)
    raw = body.encode()
    at = link["index"]
    assert raw[at["byteStart"] : at["byteEnd"]] == b"https://example.com/a"
    at = tag["index"]
    assert raw[at["byteStart"] : at["byteEnd"]] == b"#Coffee" and tag["features"][0]["tag"] == "Coffee"
    assert len(new_key()) == 13


@respx.mock
async def test_bluesky_thread_with_picture_uses_the_same_keys_on_retry() -> None:
    home = "https://shiitake.us-east.host.bsky.network"
    respx.post("https://bsky.social/xrpc/com.atproto.server.createSession").mock(
        return_value=httpx.Response(
            200,
            json={
                "did": "did:plc:a",
                "handle": "shop.bsky.social",
                "accessJwt": "j",
                "didDoc": {"service": [{"id": "#atproto_pds", "serviceEndpoint": home}]},
            },
        )
    )
    blob = {"$type": "blob", "ref": {"$link": "bafy"}, "mimeType": "image/jpeg", "size": 10}
    respx.post(f"{home}/xrpc/com.atproto.repo.uploadBlob").mock(return_value=httpx.Response(200, json={"blob": blob}))

    def written(n: int) -> httpx.Response:
        return httpx.Response(200, json={"uri": f"at://did:plc:a/app.bsky.feed.post/k{n}", "cid": f"cid{n}"})

    put = respx.post(f"{home}/xrpc/com.atproto.repo.putRecord").mock(
        side_effect=[written(1), httpx.ReadTimeout("lost"), written(2)]
    )
    req = PublishRequest(platform="bluesky", format="thread", text="One", thread=["Two"], media=[IMG])
    async with httpx.AsyncClient() as http:
        c = ctx(http, credentials={"handle": "shop.bsky.social", "app_password": "p"})
        with pytest.raises(AdapterError):
            await BlueskyAdapter().publish(c, req)
        result = await BlueskyAdapter().publish(c, req)
    sent = [json.loads(x.request.content) for x in put.calls]
    assert len(sent) == 3 and sent[1]["rkey"] == sent[2]["rkey"], "the retry rewrites the same record"
    assert sent[0]["record"]["embed"]["images"][0]["alt"] == "A cafe"
    assert sent[2]["record"]["reply"]["parent"] == {"uri": "at://did:plc:a/app.bsky.feed.post/k1", "cid": "cid1"}
    assert result.url and result.url.startswith("https://bsky.app/profile/shop.bsky.social/post/")


# ------------------------------------------------------------------ TikTok, YouTube, Pinterest


@respx.mock
async def test_tiktok_video_upload_and_waiting_never_posts_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("projectx.modules.gtm.channels.adapters.others.TIKTOK_CHUNK", 10)
    api = "https://open.tiktokapis.com/v2"
    respx.post(f"{api}/post/publish/creator_info/query/").mock(
        return_value=httpx.Response(200, json={"data": {"privacy_level_options": ["SELF_ONLY"]}})
    )
    init = respx.post(f"{api}/post/publish/video/init/").mock(
        return_value=httpx.Response(
            200, json={"data": {"publish_id": "v_pub~1", "upload_url": "https://up.tiktok.com/1"}}
        )
    )
    put = respx.put("https://up.tiktok.com/1").mock(return_value=httpx.Response(201))
    status = respx.post(f"{api}/post/publish/status/fetch/").mock(
        return_value=httpx.Response(200, json={"data": {"status": "PROCESSING_UPLOAD"}})
    )
    req = PublishRequest(platform="tiktok", format="vertical_video", text="Clip", media=[VID])
    async with httpx.AsyncClient() as http:
        c = ctx(http, size=25)
        with pytest.raises(AdapterError) as err:
            await TikTokAdapter().publish(c, req)
        assert err.value.retryable
        status.mock(return_value=httpx.Response(200, json={"data": {"status": "PUBLISH_COMPLETE"}}))
        result = await TikTokAdapter().publish(c, req)
        assert await TikTokAdapter().verify(c, result.external_id) is None, "a private post can't be looked up"
    assert init.call_count == 1
    assert json.loads(init.calls[0].request.content)["source_info"]["total_chunk_count"] == 2
    assert [x.request.headers["content-range"] for x in put.calls] == ["bytes 0-9/25", "bytes 10-24/25"]


@respx.mock
async def test_youtube_continues_a_broken_upload() -> None:
    respx.post("https://www.googleapis.com/upload/youtube/v3/videos").mock(
        return_value=httpx.Response(200, headers={"location": "https://up.googleapis.com/s1"})
    )
    put = respx.put("https://up.googleapis.com/s1").mock(
        side_effect=[
            httpx.Response(308),
            httpx.ReadTimeout("cut"),
            httpx.Response(308, headers={"range": "bytes=0-5"}),
            httpx.Response(200, json={"id": "yt1"}),
        ]
    )
    req = PublishRequest(platform="youtube", format="vertical_video", text="Clip", title="Cafe tour", media=[VID])
    async with httpx.AsyncClient() as http:
        c = ctx(http, size=10)
        with pytest.raises(AdapterError):
            await YouTubeAdapter().publish(c, req)
        result = await YouTubeAdapter().publish(c, req)
    assert result.external_id == "yt1"
    assert put.calls[3].request.headers["content-range"] == "bytes 6-9/10" and len(put.calls[3].request.content) == 4


@respx.mock
async def test_pinterest_uses_the_only_board_and_asks_when_there_are_more() -> None:
    api = "https://api.pinterest.com/v5"
    boards = respx.get(f"{api}/boards").mock(
        return_value=httpx.Response(200, json={"items": [{"id": "b1", "name": "Cafes"}]})
    )
    pins = respx.post(f"{api}/pins").mock(return_value=httpx.Response(201, json={"id": "pin1"}))
    req = PublishRequest(platform="pinterest", format="pin", text="Ideas", title="Ideas", media=[IMG, IMG2])
    async with httpx.AsyncClient() as http:
        assert (await PinterestAdapter().publish(ctx(http), req)).external_id == "pin1"
        boards.mock(return_value=httpx.Response(200, json={"items": [{"id": "b1"}, {"id": "b2"}]}))
        with pytest.raises(PlatformRejected, match="Choose a Pinterest board"):
            await PinterestAdapter().publish(ctx(http), req)
    body = json.loads(pins.calls[0].request.content)
    assert body["board_id"] == "b1" and body["media_source"]["source_type"] == "multiple_image_urls"


# ------------------------------------------------------------------ Telegram, Discord


@respx.mock
async def test_telegram_and_discord_send_media_and_all_of_a_long_text() -> None:
    bot = "https://api.telegram.org/botTOKEN"
    photo = respx.post(f"{bot}/sendPhoto").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {"message_id": 5}})
    )
    message = respx.post(f"{bot}/sendMessage").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {"message_id": 6}})
    )
    hook = respx.post("https://discord.com/api/webhooks/1/abc").mock(
        side_effect=[httpx.Response(200, json={"id": str(i), "channel_id": "7"}) for i in (1, 2)]
    )
    long = " ".join(f"Sentence number {i} is here." for i in range(110))  # ~3,000 characters
    async with httpx.AsyncClient() as http:
        tg = await TelegramAdapter().publish(
            ctx(http, credentials={"bot_token": "TOKEN"}, settings={"chat_id": "@cafe"}),
            PublishRequest(platform="telegram", format="channel_post", text=long, media=[IMG]),
        )
        dc = await DiscordAdapter().publish(
            ctx(http, credentials={"webhook_url": "https://discord.com/api/webhooks/1/abc"}),
            PublishRequest(platform="discord", format="channel_post", text=long, media=[IMG]),
        )
    assert tg.external_id == "@cafe:5" and dc.external_id == "1"
    assert photo.call_count == 1 and json.loads(message.calls[0].request.content)["text"] == long
    assert b"files[0]" in hook.calls[0].request.content and hook.call_count == 2


def test_splitting_text_loses_nothing() -> None:
    words = " ".join(f"word{i}" for i in range(900))
    parts = split_text(words, 500)
    assert all(len(p) <= 500 for p in parts) and " ".join(parts) == words
    assert split_text("x" * 1200, 500) == ["x" * 500, "x" * 500, "x" * 200]


# ------------------------------------------------------------------ pictures


def _png(width: int, height: int, mode: str = "RGBA") -> bytes:
    out = io.BytesIO()
    Image.new(mode, (width, height), (200, 30, 30, 128) if mode == "RGBA" else (200, 30, 30)).save(out, "PNG")
    return out.getvalue()


def test_pictures_are_changed_only_when_a_platform_needs_it() -> None:
    tall = _png(600, 2000)
    _, mime, width, height = fit(tall, "image/png", "instagram", "feed_image")
    assert mime == "image/jpeg" and 0.8 <= width / height <= 0.81 and max(width, height) <= 1440
    _, _, width, height = fit(tall, "image/png", "instagram", "story")
    assert (width, height) == (576, 1920)
    same, mime, *_ = fit(_png(500, 500), "image/png", "x")
    assert mime == "image/png" and same == _png(500, 500)


# ------------------------------------------------------------------ the publisher with real accounts


async def _account(services: Services, bid: uuid.UUID, platform: str, **kw: Any) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        secret = await services.vault.put(
            s, bid, kind="oauth_token", label=platform, secret=kw.get("secret", {"access_token": "old"})
        )
        account = ChannelAccount(
            business_id=bid,
            platform=platform,
            external_id=f"acct-{uuid.uuid4().hex[:6]}",
            name=f"My {platform}",
            status="connected",
            secret_id=secret,
            token_expires_at=kw.get("expires"),
            settings=kw.get("settings", {}),
        )
        s.add(account)
        await s.flush()
        return account.id


async def _queue_post(
    services: Services, bid: uuid.UUID, account_id: uuid.UUID, platform: str, body: str, **kw: Any
) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        item = ContentItem(business_id=bid, title="T", body=body, core_idea="c", status="approved")
        s.add(item)
        await s.flush()
        variant = ContentVariant(
            business_id=bid,
            content_id=item.id,
            platform=platform,
            format=kw.get("format", "text_post"),
            text=body,
            media=kw.get("media", []),
            account_id=account_id,
            status="scheduled",
        )
        s.add(variant)
        await s.flush()
        post = Post(
            business_id=bid,
            variant_id=variant.id,
            content_id=item.id,
            account_id=account_id,
            platform=platform,
            status=kw.get("status", "queued"),
            progress=kw.get("progress", {}),
            idempotency_key=f"t:{variant.id}",
            metrics={},
        )
        s.add(post)
        await s.flush()
        await enqueue(s, "gtm.publish", {"post_id": str(post.id)}, business_id=bid)
        return post.id


async def _work(services: Services) -> None:
    async with services.db.session() as s:
        await s.execute(text("UPDATE jobs SET run_at = now() WHERE status = 'queued' AND kind LIKE 'gtm.%'"))
    await Worker(services).run_until_idle()


async def _post(services: Services, bid: uuid.UUID, post_id: uuid.UUID) -> Post:
    async with services.db.tenant(bid) as s:
        post = await s.get(Post, post_id)
        assert post is not None
        return post


@respx.mock
async def test_a_two_hour_login_is_refreshed_right_before_posting(
    services: Services, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services.settings, "x_client_id", "id")
    monkeypatch.setattr(services.settings, "x_client_secret", acc.SecretStr("secret"))
    bid = uuid.UUID(business["id"])
    token = respx.post("https://api.x.com/2/oauth2/token").mock(
        return_value=httpx.Response(200, json={"access_token": "new", "refresh_token": "r2", "expires_in": 7200})
    )
    tweet = respx.post("https://api.x.com/2/tweets").mock(return_value=httpx.Response(201, json={"data": {"id": "5"}}))
    respx.get("https://api.x.com/2/tweets/5").mock(return_value=httpx.Response(200, json={"data": {"id": "5"}}))
    account_id = await _account(
        services,
        bid,
        "x",
        secret={"access_token": "old", "refresh_token": "r1"},
        expires=utcnow() - timedelta(hours=3),
    )
    post_id = await _queue_post(services, bid, account_id, "x", "Hello from the shop")
    await _work(services)
    post = await _post(services, bid, post_id)
    assert post.status == "published" and token.call_count == 1
    assert tweet.calls[0].request.headers["authorization"] == "Bearer new"
    async with services.db.tenant(bid) as s:
        account = await s.get(ChannelAccount, account_id)
        assert account is not None and account.secret_id is not None
        assert account.token_expires_at is not None and account.token_expires_at > utcnow()
        stored = await services.vault.borrow(s, bid, account.secret_id, purpose="test", actor="test")
    assert stored["refresh_token"] == "r2", "X cancels the old refresh token, so the new one must be kept"


@respx.mock
async def test_an_ended_login_asks_to_reconnect_once(
    services: Services, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services.settings, "x_client_id", "id")
    monkeypatch.setattr(services.settings, "x_client_secret", acc.SecretStr("secret"))
    bid = uuid.UUID(business["id"])
    respx.post("https://api.x.com/2/oauth2/token").mock(
        return_value=httpx.Response(400, json={"error": "invalid_grant"})
    )
    tweet = respx.post("https://api.x.com/2/tweets")
    secret = {"access_token": "old", "refresh_token": "r1"}
    account_id = await _account(services, bid, "x", secret=secret, expires=utcnow() - timedelta(hours=1))
    posts = [await _queue_post(services, bid, account_id, "x", f"Post number {i}") for i in range(2)]
    await _work(services)
    assert {(await _post(services, bid, p)).status for p in posts} == {"failed"} and tweet.call_count == 0
    async with services.db.tenant(bid) as s:
        notes = (await s.execute(select(Notification).where(Notification.kind == "account.expired"))).scalars().all()
    assert len(notes) == 1


@respx.mock
async def test_a_post_cut_off_by_a_dead_worker(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    tg = respx.post("https://api.telegram.org/botTOKEN/sendMessage").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {"message_id": 8}})
    )
    account_id = await _account(services, bid, "telegram", secret={"bot_token": "TOKEN"}, settings={"chat_id": "@shop"})
    safe = await _queue_post(services, bid, account_id, "telegram", "Safe to send", status="publishing")
    unclear = await _queue_post(
        services, bid, account_id, "telegram", "Maybe sent", status="publishing", progress={"sending": "text0"}
    )
    await _work(services)
    assert (await _post(services, bid, safe)).status == "published", "nothing had been sent, so it simply continues"
    assert (await _post(services, bid, unclear)).status == "failed" and tg.call_count == 1
    listed = (await founder.get(f"/api/v1/b/{bid}/gtm/posts")).json()["items"]
    row = next(p for p in listed if p["id"] == str(unclear))
    assert row["outcome_unknown"] is True
    res = await founder.post(f"/api/v1/b/{bid}/gtm/posts/{unclear}/live", json={"url": "https://t.me/shop/7"})
    assert res.status_code == 200 and res.json()["status"] == "published"


@respx.mock
async def test_a_failing_platform_is_given_up_on(services: Services, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    tg = respx.post("https://api.telegram.org/botTOKEN/sendMessage").mock(
        return_value=httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 5}})
    )
    account_id = await _account(services, bid, "telegram", secret={"bot_token": "TOKEN"}, settings={"chat_id": "@shop"})
    post_id = await _queue_post(services, bid, account_id, "telegram", "Busy day")
    for _ in range(15):
        await _work(services)
    assert tg.call_count == 12, "rate limits can't keep a post retrying for ever"
    async with services.db.tenant(bid) as s:
        note = await s.scalar(select(Notification).where(Notification.kind == "post.failed"))
    assert note is not None and (await _post(services, bid, post_id)).status == "failed"


# ------------------------------------------------------------------ signing in


def _settings(**kw: Any) -> Settings:
    return Settings(
        env="test",
        meta_app_id="m",
        meta_app_secret="s",
        threads_app_id="t",
        threads_app_secret="s",
        linkedin_client_id="l",
        linkedin_client_secret="s",
        **kw,
    )


@respx.mock
async def test_threads_login_is_swapped_for_the_lasting_one() -> None:
    respx.post("https://graph.threads.com/oauth/access_token").mock(
        return_value=httpx.Response(200, json={"access_token": "hour", "user_id": 1})
    )
    respx.get("https://graph.threads.com/access_token").mock(
        return_value=httpx.Response(200, json={"access_token": "sixty", "expires_in": 5183944})
    )
    async with httpx.AsyncClient() as http:
        tokens = await acc.exchange_code("threads", _settings(), http, code="c", verifier=None)
    assert tokens["access_token"] == "sixty" and tokens["expires_in"] == 5183944


@respx.mock
async def test_meta_login_lists_every_page_and_says_when_there_is_none() -> None:
    respx.get(f"{G}/oauth/access_token").mock(
        return_value=httpx.Response(200, json={"access_token": "long", "expires_in": 5184000})
    )

    def page(n: int) -> dict[str, Any]:
        return {"id": str(n), "name": f"Page {n}", "access_token": f"pt{n}"}

    accounts = respx.get(f"{G}/me/accounts").mock(
        side_effect=[
            httpx.Response(200, json={"data": [page(1)], "paging": {"cursors": {"after": "A"}, "next": "https://x"}}),
            httpx.Response(200, json={"data": [page(2)], "paging": {"cursors": {"after": "B"}}}),
            httpx.Response(200, json={"data": [page(1)]}),
        ]
    )
    async with httpx.AsyncClient() as http:
        found = await acc.accounts_from_tokens("facebook", _settings(), http, {"access_token": "short"})
        assert [f.info.external_id for f in found] == ["1", "2"] and found[0].expires_in is None
        with pytest.raises(acc.NothingToConnect, match="Instagram"):
            await acc.accounts_from_tokens("instagram", _settings(), http, {"access_token": "short"})
    assert accounts.calls[1].request.url.params["after"] == "A"


@respx.mock
async def test_linkedin_pages_appear_once_approved() -> None:
    plain, approved = _settings(), _settings(linkedin_pages_enabled=True)
    assert "w_organization_social" not in acc.oauth_config("linkedin", plain).scopes
    assert "w_organization_social" in acc.oauth_config("linkedin", approved).scopes
    respx.get("https://api.linkedin.com/v2/userinfo").mock(
        return_value=httpx.Response(200, json={"sub": "me1", "name": "Ada"})
    )
    respx.get(f"{LI}/organizationAcls").mock(
        return_value=httpx.Response(200, json={"elements": [{"organization": "urn:li:organization:55"}]})
    )
    respx.get(f"{LI}/organizations/55").mock(return_value=httpx.Response(200, json={"localizedName": "Ada's Cafe"}))
    async with httpx.AsyncClient() as http:
        tokens = {"access_token": "t", "expires_in": 5184000}
        found = await acc.accounts_from_tokens("linkedin", approved, http, tokens)
    assert [f.info.name for f in found] == ["Ada", "Ada's Cafe"]
    assert found[1].settings["organization_urn"] == "urn:li:organization:55"


async def test_a_login_only_a_person_can_renew_is_warned_about_once(
    services: Services, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _account(services, bid, "instagram", expires=utcnow() + timedelta(days=3))
    for _ in range(2):
        await acc.refresh_expiring_tokens(services, utcnow())
    async with services.db.tenant(bid) as s:
        notes = (await s.execute(select(Notification).where(Notification.kind == "account.expiring"))).scalars().all()
    assert len(notes) == 1 and "Reconnect Instagram by" in notes[0].title


def test_account_info_type_is_exported() -> None:
    assert AccountInfo(external_id="1", name="n").capabilities == {}
