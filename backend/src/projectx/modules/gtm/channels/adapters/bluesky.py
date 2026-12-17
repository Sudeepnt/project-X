"""Bluesky (AT Protocol) with an app password: free, instant, no app review.

The record key is chosen before sending, and ``putRecord`` with the same key writes the same record, so a retry after
a lost answer can't post twice."""

from __future__ import annotations

import re
import secrets
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from projectx.modules.gtm.channels.adapters.base import (
    AccountInfo,
    AdapterContext,
    AuthExpired,
    PlatformRejected,
    PublishRequest,
    PublishResult,
    call,
    once,
    remember,
)

ENTRY = "https://bsky.social"
POST = "app.bsky.feed.post"
MAX_IMAGE = 2_000_000
MAX_VIDEO = 300_000_000
_URL = re.compile(r"https?://[^\s<>\"')\]]+")
_TAG = re.compile(r"(?<!\S)#([^\s#.,;:!?()\[\]{}\"']*[^\W\d_][^\s#.,;:!?()\[\]{}\"']*)")
_ALPHABET = "234567abcdefghijklmnopqrstuvwxyz"


def new_key() -> str:
    """A timestamp id (TID): microseconds plus a random clock id, in sortable base 32."""
    n = (int(time.time() * 1_000_000) << 10) | secrets.randbelow(1024)
    return "".join(_ALPHABET[(n >> (5 * i)) & 31] for i in reversed(range(13)))


def facets(text: str) -> list[dict[str, Any]]:
    """Links and hashtags only work if marked by their byte positions in the UTF-8 text."""

    def span(start: int, end: int) -> dict[str, int]:
        return {"byteStart": len(text[:start].encode()), "byteEnd": len(text[:end].encode())}

    out: list[dict[str, Any]] = []
    for m in _URL.finditer(text):
        uri = m.group(0).rstrip(".,;:!?")
        out.append(
            {
                "index": span(m.start(), m.start() + len(uri)),
                "features": [{"$type": "app.bsky.richtext.facet#link", "uri": uri}],
            }
        )
    for m in _TAG.finditer(text):
        out.append(
            {
                "index": span(m.start(), m.end()),
                "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": m.group(1)}],
            }
        )
    return out


def _home(session: dict[str, Any]) -> str:
    """The server that holds this account, if it is one of Bluesky's own; otherwise their front door."""
    for service in (session.get("didDoc") or {}).get("service") or []:
        endpoint = str(service.get("serviceEndpoint") or "")
        host = urlsplit(endpoint).hostname or ""
        if endpoint.startswith("https://") and host.endswith(".bsky.network"):
            return f"https://{host}"
    return ENTRY


class BlueskyAdapter:
    platform = "bluesky"

    async def _session(self, ctx: AdapterContext) -> dict[str, Any]:
        """One sign-in per piece of work, kept in memory only."""
        cached = ctx.credentials.get("_session")
        if isinstance(cached, dict):
            return cached
        try:
            response = await call(
                ctx,
                "POST",
                f"{ENTRY}/xrpc/com.atproto.server.createSession",
                platform="Bluesky",
                json={"identifier": ctx.credentials["handle"], "password": ctx.credentials["app_password"]},
            )
        except AuthExpired as exc:
            raise AuthExpired("Bluesky didn't accept the handle and app password") from exc
        session: dict[str, Any] = response.json()
        session["home"] = _home(session)
        ctx.credentials = {**ctx.credentials, "_session": session}
        return session

    async def _xrpc(
        self, ctx: AdapterContext, method: str, name: str, *, creates: bool = False, **kwargs: Any
    ) -> dict[str, Any]:
        session = await self._session(ctx)
        headers = {"Authorization": f"Bearer {session['accessJwt']}", **kwargs.pop("headers", {})}
        response = await call(
            ctx,
            method,
            f"{session['home']}/xrpc/{name}",
            platform="Bluesky",
            creates=creates,
            headers=headers,
            **kwargs,
        )
        body: dict[str, Any] = response.json() if response.content else {}
        return body

    async def _blob(self, ctx: AdapterContext, media: dict[str, Any]) -> dict[str, Any]:
        data, mime = await ctx.read(media)
        video = media.get("kind") == "video"
        if len(data) > (MAX_VIDEO if video else MAX_IMAGE):
            raise PlatformRejected(f"Bluesky takes {'videos up to 300' if video else 'images up to 2'} MB")
        if video and mime != "video/mp4":
            raise PlatformRejected("Bluesky takes MP4 videos only")
        sent = await self._xrpc(
            ctx,
            "POST",
            "com.atproto.repo.uploadBlob",
            content=data,
            headers={"Content-Type": mime},
            timeout=300,
        )
        return {"blob": sent["blob"]}

    async def _embed(self, ctx: AdapterContext, req: PublishRequest) -> dict[str, Any] | None:
        if video := req.video:
            blob = (await remember(ctx, "video", lambda: self._blob(ctx, video)))["blob"]
            return {"$type": "app.bsky.embed.video", "video": blob, "alt": str(video.get("alt_text") or "")}
        images = []
        for n, m in enumerate(req.images[:4]):
            blob = (await remember(ctx, f"image{n}", lambda m=m: self._blob(ctx, m)))["blob"]  # type: ignore[misc]
            entry: dict[str, Any] = {"image": blob, "alt": str(m.get("alt_text") or "")}
            if m.get("width") and m.get("height"):
                entry["aspectRatio"] = {"width": int(m["width"]), "height": int(m["height"])}
            images.append(entry)
        if images:
            return {"$type": "app.bsky.embed.images", "images": images}
        if req.document:
            raise PlatformRejected("Bluesky can't show documents; use images instead")
        if link := _URL.search(req.text):
            uri = link.group(0).rstrip(".,;:!?")
            return {
                "$type": "app.bsky.embed.external",
                "external": {"uri": uri, "title": (req.title or uri)[:300], "description": ""},
            }
        return None

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        session = await self._session(ctx)
        embed = await self._embed(ctx, req)
        root: dict[str, str] | None = None
        previous: dict[str, str] | None = None
        key = ""
        for n, part in enumerate([req.text, *req.thread]):

            async def choose() -> dict[str, Any]:
                return {
                    "key": new_key(),
                    "at": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                }

            chosen = await remember(ctx, f"key{n}", choose)
            record: dict[str, Any] = {"$type": POST, "text": part, "createdAt": chosen["at"]}
            if marks := facets(part):
                record["facets"] = marks
            if n == 0 and embed:
                record["embed"] = embed
            if root and previous:
                record["reply"] = {"root": root, "parent": previous}

            async def send(record: dict[str, Any] = record, rkey: str = chosen["key"]) -> dict[str, Any]:
                body = await self._xrpc(
                    ctx,
                    "POST",
                    "com.atproto.repo.putRecord",
                    creates=True,
                    json={"repo": session["did"], "collection": POST, "rkey": rkey, "record": record},
                )
                return {"uri": body["uri"], "cid": body["cid"]}

            async def again() -> dict[str, Any] | None:
                return None  # same key, same record: writing it again changes nothing

            sent = await once(ctx, f"part{n}", send, find=again)
            previous = {"uri": sent["uri"], "cid": sent["cid"]}
            if root is None:
                root, key = previous, chosen["key"]
        assert root is not None
        return PublishResult(
            external_id=root["uri"],
            url=f"https://bsky.app/profile/{session.get('handle') or session['did']}/post/{key}",
        )

    async def _posts(self, ctx: AdapterContext, uris: list[str]) -> list[dict[str, Any]]:
        body = await self._xrpc(ctx, "GET", "app.bsky.feed.getPosts", params=[("uris", u) for u in uris])
        return list(body.get("posts") or [])

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool | None:
        return bool(await self._posts(ctx, [external_id]))

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        session = await self._session(ctx)
        await self._xrpc(
            ctx,
            "POST",
            "com.atproto.repo.deleteRecord",
            json={"repo": session["did"], "collection": POST, "rkey": external_id.rsplit("/", 1)[-1]},
        )

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for i in range(0, len(external_ids), 25):
            for post in await self._posts(ctx, external_ids[i : i + 25]):
                likes, replies = float(post.get("likeCount") or 0), float(post.get("replyCount") or 0)
                shares = float(post.get("repostCount") or 0) + float(post.get("quoteCount") or 0)
                out[str(post["uri"])] = {
                    "likes": likes,
                    "comments": replies,
                    "shares": shares,
                    "engagements": likes + replies + shares,
                }
        return out

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        session = await self._session(ctx)
        profile = await self._xrpc(ctx, "GET", "app.bsky.actor.getProfile", params={"actor": session["did"]})
        return AccountInfo(
            external_id=session["did"],
            name=profile.get("displayName") or profile.get("handle") or "Bluesky",
            handle=profile.get("handle"),
            avatar_url=profile.get("avatar"),
            followers=profile.get("followersCount"),
        )
