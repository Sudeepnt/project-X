"""X API v2 with user-context OAuth 2.0 tokens. Pay-per-use: links cost more (see platforms)."""

from __future__ import annotations

import asyncio
from typing import Any

from projectx.modules.gtm.channels.adapters.base import (
    AccountInfo,
    AdapterContext,
    AdapterError,
    PlatformRejected,
    PublishRequest,
    PublishResult,
    call,
    once,
    raise_for_status,
    remember,
)

API = "https://api.x.com/2"
SEGMENT = 4 * 1024 * 1024
MAX_IMAGE = 5 * 1024 * 1024


class XAdapter:
    platform = "x"

    def _auth(self, ctx: AdapterContext) -> dict[str, str]:
        return {"Authorization": f"Bearer {ctx.credentials['access_token']}"}

    def _headers(self, ctx: AdapterContext) -> dict[str, str]:
        return {**self._auth(ctx), "Content-Type": "application/json"}

    async def _upload(self, ctx: AdapterContext, media: dict[str, Any]) -> dict[str, Any]:
        """Chunked upload: initialize, append, finalize, then wait while X processes a video."""
        data, mime = await ctx.read(media)
        video = media.get("kind") == "video"
        if not video and len(data) > MAX_IMAGE:
            raise PlatformRejected("X takes images up to 5 MB")
        category = "tweet_video" if video else ("tweet_gif" if mime == "image/gif" else "tweet_image")
        started = await call(
            ctx,
            "POST",
            f"{API}/media/upload/initialize",
            platform="X",
            json={"media_type": mime, "total_bytes": len(data), "media_category": category},
            headers=self._headers(ctx),
        )
        media_id = str(started.json()["data"]["id"])
        for index, start in enumerate(range(0, len(data), SEGMENT)):
            await call(
                ctx,
                "POST",
                f"{API}/media/upload/{media_id}/append",
                platform="X",
                data={"segment_index": str(index)},
                files={"media": ("part", data[start : start + SEGMENT], "application/octet-stream")},
                headers=self._auth(ctx),
                timeout=120,
            )
        finished = await call(
            ctx, "POST", f"{API}/media/upload/{media_id}/finalize", platform="X", headers=self._headers(ctx)
        )
        info = (finished.json().get("data") or {}).get("processing_info")
        for _ in range(60):
            if not info or info.get("state") == "succeeded":
                break
            if info.get("state") == "failed":
                raise PlatformRejected(f"X couldn't process the file: {(info.get('error') or {}).get('message', '')}")
            await asyncio.sleep(min(float(info.get("check_after_secs") or 2), 15))
            status = await call(
                ctx,
                "GET",
                f"{API}/media/upload",
                platform="X",
                params={"command": "STATUS", "media_id": media_id},
                headers=self._auth(ctx),
            )
            info = (status.json().get("data") or {}).get("processing_info")
        else:
            raise AdapterError("X is still processing the video", retry_after=120)
        if alt := media.get("alt_text"):  # helps people using screen readers; never worth failing the post
            await ctx.http.post(
                f"{API}/media/metadata",
                json={"id": media_id, "metadata": {"alt_text": {"text": str(alt)[:1000]}}},
                headers=self._headers(ctx),
            )
        return {"id": media_id}

    async def _find(self, ctx: AdapterContext, text: str) -> dict[str, Any] | None:
        """Did an earlier, cut-off attempt go through? Look at the account's latest posts."""
        response = await call(
            ctx,
            "GET",
            f"{API}/users/{ctx.account_external_id}/tweets",
            platform="X",
            params={"max_results": 10, "tweet.fields": "text"},
            headers=self._auth(ctx),
        )
        start = " ".join(text.split())[:60]  # X rewrites links, so compare the beginning
        for tweet in response.json().get("data") or []:
            if start and " ".join(str(tweet.get("text", "")).split()).startswith(start.split("http")[0].strip()):
                return {"id": str(tweet["id"])}
        return None

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        chosen = [req.video] if req.video else req.images[:4]
        if req.document and not chosen:
            raise PlatformRejected("X can't show documents; use images instead")
        media_ids = []
        for n, m in enumerate(chosen):
            media_ids.append((await remember(ctx, f"media{n}", lambda m=m: self._upload(ctx, m)))["id"])  # type: ignore[misc]
        previous: str | None = None
        first: str | None = None
        for n, part in enumerate([req.text, *req.thread]):
            body: dict[str, Any] = {"text": part}
            if previous:
                body["reply"] = {"in_reply_to_tweet_id": previous}
            elif media_ids:
                body["media"] = {"media_ids": media_ids}
            if req.ai_label == "api_flag":
                body["made_with_ai"] = True

            async def send(body: dict[str, Any] = body) -> dict[str, Any]:
                response = await call(
                    ctx, "POST", f"{API}/tweets", platform="X", creates=True, json=body, headers=self._headers(ctx)
                )
                return {"id": str(response.json()["data"]["id"])}

            previous = (await once(ctx, f"part{n}", send, find=lambda part=part: self._find(ctx, part)))["id"]  # type: ignore[misc]
            first = first or previous
        assert first is not None
        handle = ctx.settings.get("handle") or "i"
        return PublishResult(external_id=first, url=f"https://x.com/{handle}/status/{first}")

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool | None:
        response = await ctx.http.get(f"{API}/tweets/{external_id}", headers=self._auth(ctx))
        if response.status_code in (402, 429) or response.status_code >= 500:
            return None
        return response.status_code == 200 and "data" in response.json()

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        response = await ctx.http.delete(f"{API}/tweets/{external_id}", headers=self._auth(ctx))
        raise_for_status(response, "X")

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for i in range(0, len(external_ids), 100):
            chunk = external_ids[i : i + 100]
            response = await ctx.http.get(
                f"{API}/tweets",
                headers=self._auth(ctx),
                params={"ids": ",".join(chunk), "tweet.fields": "public_metrics"},
            )
            raise_for_status(response, "X")
            for tweet in response.json().get("data", []):
                m = tweet.get("public_metrics", {})
                engagements = sum(
                    int(m.get(k, 0))
                    for k in ("like_count", "reply_count", "retweet_count", "quote_count", "bookmark_count")
                )
                out[str(tweet["id"])] = {
                    "impressions": m.get("impression_count", 0),
                    "reach": m.get("impression_count", 0),
                    "engagements": engagements,
                    "likes": m.get("like_count", 0),
                    "comments": m.get("reply_count", 0),
                    "shares": m.get("retweet_count", 0) + m.get("quote_count", 0),
                    "saves": m.get("bookmark_count", 0),
                }
        return out

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        response = await ctx.http.get(
            f"{API}/users/me", headers=self._auth(ctx), params={"user.fields": "public_metrics,profile_image_url"}
        )
        raise_for_status(response, "X")
        user = response.json()["data"]
        return AccountInfo(
            external_id=str(user["id"]),
            name=user.get("name", ""),
            handle=user.get("username"),
            avatar_url=user.get("profile_image_url"),
            followers=(user.get("public_metrics") or {}).get("followers_count"),
        )
