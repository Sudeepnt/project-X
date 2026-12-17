"""Pinterest (v5), TikTok (Content Posting API), YouTube (Data API v3) and Ayrshare (a unified social API used to
launch to many customers before our own app approvals)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from projectx.modules.gtm.channels.adapters.base import (
    AccountInfo,
    AdapterContext,
    AdapterError,
    PlatformRejected,
    PublishRequest,
    PublishResult,
    call,
    forget,
    once,
    public_url,
    raise_for_status,
    remember,
)

TIKTOK_CHUNK = 32 * 1024 * 1024  # between TikTok's 5 MB minimum and 64 MB maximum


class PinterestAdapter:
    platform = "pinterest"
    API = "https://api.pinterest.com/v5"

    def _headers(self, ctx: AdapterContext) -> dict[str, str]:
        return {"Authorization": f"Bearer {ctx.credentials['access_token']}", "Content-Type": "application/json"}

    async def boards(self, ctx: AdapterContext) -> list[dict[str, str]]:
        response = await call(
            ctx,
            "GET",
            f"{self.API}/boards",
            platform="Pinterest",
            params={"page_size": 100},
            headers=self._headers(ctx),
        )
        return [{"id": str(b["id"]), "name": str(b.get("name", ""))} for b in response.json().get("items") or []]

    async def _video(self, ctx: AdapterContext, media: dict[str, Any]) -> dict[str, Any]:
        data, mime = await ctx.read(media)
        opened = (
            await call(
                ctx,
                "POST",
                f"{self.API}/media",
                platform="Pinterest",
                json={"media_type": "video"},
                headers=self._headers(ctx),
            )
        ).json()
        await call(
            ctx,
            "POST",
            opened["upload_url"],
            platform="Pinterest",
            data=opened.get("upload_parameters") or {},
            files={"file": ("video.mp4", data, mime)},
            timeout=300,
        )
        for _ in range(60):
            state = (
                await call(
                    ctx,
                    "GET",
                    f"{self.API}/media/{opened['media_id']}",
                    platform="Pinterest",
                    headers=self._headers(ctx),
                )
            ).json()
            if state.get("status") == "succeeded":
                return {"id": str(opened["media_id"])}
            if state.get("status") == "failed":
                raise PlatformRejected("Pinterest couldn't process the video")
            await asyncio.sleep(3)
        raise AdapterError("Pinterest is still processing the video", retry_after=120)

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        if not req.images and not req.video:
            raise PlatformRejected("Pins need an image or a video")
        board = ctx.settings.get("board_id")
        if not board:
            boards = await self.boards(ctx)
            if len(boards) != 1:
                raise PlatformRejected("Choose a Pinterest board in the account settings")
            board = boards[0]["id"]
        title = (req.title or "")[:100]
        link = ctx.settings.get("link")
        if video := req.video:
            media_id = (await remember(ctx, "video", lambda: self._video(ctx, video)))["id"]
            source: dict[str, Any] = {"source_type": "video_id", "media_id": media_id}
            if req.images:
                source["cover_image_url"] = public_url(req.images[0], "Pinterest")
            else:
                source["cover_image_key_frame_time"] = 1
        elif len(req.images) > 1:
            source = {
                "source_type": "multiple_image_urls",
                "items": [
                    {"url": public_url(m, "Pinterest"), "title": title, **({"link": link} if link else {})}
                    for m in req.images[:5]
                ],
            }
        else:
            source = {"source_type": "image_url", "url": public_url(req.images[0], "Pinterest")}
        body: dict[str, Any] = {
            "board_id": board,
            "title": title,
            "description": req.text[:500],
            "media_source": source,
        }
        if alt := (req.images[0].get("alt_text") if req.images else None):
            body["alt_text"] = str(alt)[:500]
        if link:
            body["link"] = link

        async def send() -> dict[str, Any]:
            response = await call(
                ctx,
                "POST",
                f"{self.API}/pins",
                platform="Pinterest",
                creates=True,
                json=body,
                headers=self._headers(ctx),
            )
            return {"id": str(response.json()["id"])}

        pin_id = (await once(ctx, "post", send))["id"]
        return PublishResult(external_id=pin_id, url=f"https://www.pinterest.com/pin/{pin_id}/")

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool:
        return (await ctx.http.get(f"{self.API}/pins/{external_id}", headers=self._headers(ctx))).status_code == 200

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        response = await ctx.http.delete(f"{self.API}/pins/{external_id}", headers=self._headers(ctx))
        if response.status_code != 404:
            raise_for_status(response, "Pinterest")

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        end = datetime.now(UTC).date()
        for pin in external_ids:
            response = await ctx.http.get(
                f"{self.API}/pins/{pin}/analytics",
                headers=self._headers(ctx),
                params={
                    "start_date": (end - timedelta(days=30)).isoformat(),
                    "end_date": end.isoformat(),
                    "metric_types": "IMPRESSION,SAVE,PIN_CLICK,OUTBOUND_CLICK",
                },
            )
            if response.status_code != 200:
                continue
            summary = (response.json().get("all") or {}).get("summary_metrics", {})
            out[pin] = {
                "impressions": summary.get("IMPRESSION", 0),
                "reach": summary.get("IMPRESSION", 0),
                "saves": summary.get("SAVE", 0),
                "clicks": summary.get("OUTBOUND_CLICK", 0),
                "engagements": summary.get("SAVE", 0) + summary.get("PIN_CLICK", 0),
            }
        return out

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        response = await ctx.http.get(f"{self.API}/user_account", headers=self._headers(ctx))
        raise_for_status(response, "Pinterest")
        d = response.json()
        return AccountInfo(
            external_id=str(d.get("id") or d.get("username")),
            name=d.get("username", "Pinterest"),
            handle=d.get("username"),
            followers=d.get("follower_count"),
            avatar_url=d.get("profile_image"),
        )


class TikTokAdapter:
    platform = "tiktok"
    API = "https://open.tiktokapis.com/v2"

    def _headers(self, ctx: AdapterContext) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {ctx.credentials['access_token']}",
            "Content-Type": "application/json; charset=UTF-8",
        }

    async def _privacy(self, ctx: AdapterContext) -> tuple[str, dict[str, Any]]:
        """TikTok wants the creator's own current choices respected, so ask before every post."""
        response = await call(
            ctx, "POST", f"{self.API}/post/publish/creator_info/query/", platform="TikTok", headers=self._headers(ctx)
        )
        creator = response.json().get("data") or {}
        allowed = [str(x) for x in creator.get("privacy_level_options") or []]
        # Unaudited apps may only post privately (SELF_ONLY).
        wanted = str(
            ctx.settings.get("privacy_level") or ("PUBLIC_TO_EVERYONE" if ctx.settings.get("audited") else "SELF_ONLY")
        )
        if allowed and wanted not in allowed:
            raise PlatformRejected(f"This TikTok account doesn't allow {wanted}; it allows {', '.join(allowed)}")
        return wanted, creator

    async def _open(self, ctx: AdapterContext, req: PublishRequest) -> dict[str, Any]:
        privacy, creator = await self._privacy(ctx)
        comments_off = bool(creator.get("comment_disabled"))
        if video := req.video:
            data, mime = await ctx.read(video)
            size = len(data)
            chunk = size if size <= TIKTOK_CHUNK else TIKTOK_CHUNK
            count = max(1, size // chunk)  # the last chunk carries the remainder
            started = await call(
                ctx,
                "POST",
                f"{self.API}/post/publish/video/init/",
                platform="TikTok",
                creates=True,
                json={
                    "post_info": {
                        "title": req.text[:2200],
                        "privacy_level": privacy,
                        "disable_comment": comments_off,
                        "is_aigc": req.ai_label == "api_flag",
                    },
                    "source_info": {
                        "source": "FILE_UPLOAD",
                        "video_size": size,
                        "chunk_size": chunk,
                        "total_chunk_count": count,
                    },
                },
                headers=self._headers(ctx),
            )
            opened = started.json()["data"]
            for n in range(count):
                start = n * chunk
                end = size if n == count - 1 else start + chunk
                await call(
                    ctx,
                    "PUT",
                    opened["upload_url"],
                    platform="TikTok",
                    content=data[start:end],
                    headers={"Content-Type": mime, "Content-Range": f"bytes {start}-{end - 1}/{size}"},
                    timeout=300,
                )
            return {"id": str(opened["publish_id"])}
        started = await call(
            ctx,
            "POST",
            f"{self.API}/post/publish/content/init/",
            platform="TikTok",
            creates=True,
            json={
                "post_info": {
                    "title": (req.title or req.text.split("\n")[0])[:90],
                    "description": req.text[:4000],
                    "privacy_level": privacy,
                    "disable_comment": comments_off,
                    "auto_add_music": True,
                },
                "source_info": {
                    "source": "PULL_FROM_URL",  # the only way TikTok takes photos; needs a verified domain
                    "photo_cover_index": 0,
                    "photo_images": [public_url(m, "TikTok") for m in req.images[:35]],
                },
                "post_mode": "DIRECT_POST",
                "media_type": "PHOTO",
            },
            headers=self._headers(ctx),
        )
        return {"id": str(started.json()["data"]["publish_id"])}

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        if not req.video and not req.images:
            raise PlatformRejected("TikTok posts need a video or photos")
        publish_id = (await once(ctx, "post", lambda: self._open(ctx, req)))["id"]
        for _ in range(40):
            await asyncio.sleep(3)
            status = await call(
                ctx,
                "POST",
                f"{self.API}/post/publish/status/fetch/",
                platform="TikTok",
                json={"publish_id": publish_id},
                headers=self._headers(ctx),
            )
            data = status.json().get("data", {})
            if data.get("status") == "PUBLISH_COMPLETE":
                ids = data.get("publicaly_available_post_id") or []  # TikTok's own spelling; empty for private posts
                return PublishResult(
                    external_id=str(ids[0]) if ids else publish_id,
                    extra={"publish_id": publish_id, "private": not ids},
                )
            if data.get("status") == "FAILED":
                raise PlatformRejected(f"TikTok failed the upload: {data.get('fail_reason')}")
        raise AdapterError("TikTok is still processing", retry_after=180)  # the next attempt only asks again

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool | None:
        if not external_id.isdigit():
            return None  # a private post has no public id to look up
        response = await ctx.http.post(
            f"{self.API}/video/query/",
            params={"fields": "id"},
            headers=self._headers(ctx),
            json={"filters": {"video_ids": [external_id]}},
        )
        return response.status_code == 200 and bool(response.json().get("data", {}).get("videos"))

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        raise PlatformRejected("TikTok doesn't allow deleting videos through the API; delete it in the app")

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        response = await ctx.http.post(
            f"{self.API}/video/query/",
            headers=self._headers(ctx),
            params={"fields": "id,view_count,like_count,comment_count,share_count"},
            json={"filters": {"video_ids": external_ids[:20]}},
        )
        if response.status_code != 200:
            return {}
        out: dict[str, dict[str, float]] = {}
        for v in response.json().get("data", {}).get("videos", []):
            engagements = v.get("like_count", 0) + v.get("comment_count", 0) + v.get("share_count", 0)
            out[str(v["id"])] = {
                "impressions": v.get("view_count", 0),
                "reach": v.get("view_count", 0),
                "likes": v.get("like_count", 0),
                "comments": v.get("comment_count", 0),
                "shares": v.get("share_count", 0),
                "engagements": engagements,
            }
        return out

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        response = await ctx.http.get(
            f"{self.API}/user/info/",
            headers=self._headers(ctx),
            params={"fields": "open_id,display_name,avatar_url,follower_count"},
        )
        raise_for_status(response, "TikTok")
        u = response.json().get("data", {}).get("user", {})
        return AccountInfo(
            external_id=str(u.get("open_id")),
            name=u.get("display_name", "TikTok"),
            avatar_url=u.get("avatar_url"),
            followers=u.get("follower_count"),
        )


class YouTubeAdapter:
    platform = "youtube"
    MAX_BYTES = 512 * 1024 * 1024

    def _auth(self, ctx: AdapterContext) -> dict[str, str]:
        return {"Authorization": f"Bearer {ctx.credentials['access_token']}"}

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        if req.video is None:
            raise PlatformRejected("YouTube uploads need a video")
        title = (req.title or req.text.split("\n")[0])[:100].replace("<", "").replace(">", "")
        if req.format == "vertical_video" and "#shorts" not in title.lower():
            title = f"{title[:91]} #Shorts"
        metadata = {
            "snippet": {"title": title, "description": req.text[:5000].replace("<", "").replace(">", "")},
            "status": {
                "privacyStatus": ctx.settings.get("privacy", "public"),
                "selfDeclaredMadeForKids": False,
                "containsSyntheticMedia": req.ai_label == "api_flag",
            },
        }
        data, mime = await ctx.read(req.video)
        if len(data) > self.MAX_BYTES:
            raise PlatformRejected("The video is larger than 512 MB")

        async def open_session() -> dict[str, Any]:
            start = await call(
                ctx,
                "POST",
                "https://www.googleapis.com/upload/youtube/v3/videos",
                platform="YouTube",
                params={"uploadType": "resumable", "part": "snippet,status"},
                json=metadata,
                headers={
                    **self._auth(ctx),
                    "X-Upload-Content-Type": mime,
                    "X-Upload-Content-Length": str(len(data)),
                },
            )
            return {"url": start.headers["location"]}

        session = (await remember(ctx, "session", open_session))["url"]
        # Ask how much arrived (nothing on the first try), then send the rest. The same session can't post twice.
        asked = await ctx.http.put(session, headers={"Content-Range": f"bytes */{len(data)}", "Content-Length": "0"})
        if asked.status_code == 404:
            await forget(ctx, "session")
            raise AdapterError("YouTube's upload session expired; starting again", retry_after=5)
        if asked.status_code in (200, 201):
            video_id = str(asked.json()["id"])
        else:
            got = asked.headers.get("range", "")
            offset = int(got.rsplit("-", 1)[-1]) + 1 if got else 0
            upload = await call(
                ctx,
                "PUT",
                session,
                platform="YouTube",
                content=data[offset:],
                headers={"Content-Type": mime, "Content-Range": f"bytes {offset}-{len(data) - 1}/{len(data)}"},
                timeout=600,
            )
            video_id = str(upload.json()["id"])
        return PublishResult(external_id=video_id, url=f"https://www.youtube.com/watch?v={video_id}")

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool:
        response = await ctx.http.get(
            "https://www.googleapis.com/youtube/v3/videos",
            headers=self._auth(ctx),
            params={"part": "id", "id": external_id},
        )
        return response.status_code == 200 and bool(response.json().get("items"))

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        response = await ctx.http.delete(
            "https://www.googleapis.com/youtube/v3/videos", headers=self._auth(ctx), params={"id": external_id}
        )
        if response.status_code != 404:
            raise_for_status(response, "YouTube")

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        items: list[dict[str, Any]] = []
        for i in range(0, len(external_ids), 50):
            response = await ctx.http.get(
                "https://www.googleapis.com/youtube/v3/videos",
                headers=self._auth(ctx),
                params={"part": "statistics", "id": ",".join(external_ids[i : i + 50])},
            )
            if response.status_code == 200:
                items += response.json().get("items", [])
        for item in items:
            s = {k: float(v) for k, v in item.get("statistics", {}).items()}
            out[str(item["id"])] = {
                "impressions": s.get("viewCount", 0),
                "reach": s.get("viewCount", 0),
                "likes": s.get("likeCount", 0),
                "comments": s.get("commentCount", 0),
                "engagements": s.get("likeCount", 0) + s.get("commentCount", 0),
            }
        return out

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        response = await ctx.http.get(
            "https://www.googleapis.com/youtube/v3/channels",
            headers=self._auth(ctx),
            params={"part": "snippet,statistics", "mine": "true"},
        )
        raise_for_status(response, "YouTube")
        items = response.json().get("items") or []
        if not items:
            raise PlatformRejected("This Google account has no YouTube channel")
        c = items[0]
        return AccountInfo(
            external_id=str(c["id"]),
            name=c["snippet"]["title"],
            avatar_url=((c["snippet"].get("thumbnails") or {}).get("default") or {}).get("url"),
            followers=int(c.get("statistics", {}).get("subscriberCount", 0) or 0),
        )


class AyrshareAdapter:
    """One adapter for many platforms through Ayrshare profiles (multi-customer launch mode)."""

    API = "https://api.ayrshare.com/api"

    def __init__(self, platform: str, api_key: str) -> None:
        self.platform = platform
        self._key = api_key

    def _headers(self, ctx: AdapterContext) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._key}",
            "Profile-Key": str(ctx.credentials["profile_key"]),
            "Content-Type": "application/json",
        }

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        body: dict[str, Any] = {"post": req.text, "platforms": [self.platform if self.platform != "x" else "twitter"]}
        if req.media:
            body["mediaUrls"] = [m["url"] for m in req.media]
        response = await ctx.http.post(f"{self.API}/post", json=body, headers=self._headers(ctx))
        raise_for_status(response, "Ayrshare")
        data = response.json()
        ids = data.get("postIds") or [{}]
        return PublishResult(external_id=str(data.get("id")), url=ids[0].get("postUrl"), extra={"post_ids": ids})

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool:
        response = await ctx.http.get(f"{self.API}/post/{external_id}", headers=self._headers(ctx))
        return response.status_code == 200 and response.json().get("status") in ("success", "posted", None)

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        response = await ctx.http.request(
            "DELETE", f"{self.API}/post", json={"id": external_id}, headers=self._headers(ctx)
        )
        raise_for_status(response, "Ayrshare")

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for external_id in external_ids:
            response = await ctx.http.post(
                f"{self.API}/analytics/post", json={"id": external_id}, headers=self._headers(ctx)
            )
            if response.status_code != 200:
                continue
            platform_data = response.json().get(self.platform if self.platform != "x" else "twitter", {})
            analytics = platform_data.get("analytics", {}) if isinstance(platform_data, dict) else {}
            likes = float(analytics.get("likeCount", analytics.get("likes", 0)) or 0)
            comments = float(analytics.get("commentCount", analytics.get("comments", 0)) or 0)
            out[external_id] = {
                "likes": likes,
                "comments": comments,
                "engagements": likes + comments,
                "impressions": float(analytics.get("impressionCount", 0) or 0),
            }
        return out

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        response = await ctx.http.get(f"{self.API}/user", headers=self._headers(ctx))
        raise_for_status(response, "Ayrshare")
        d = response.json()
        return AccountInfo(
            external_id=str(ctx.credentials["profile_key"])[:40],
            name=d.get("title") or "Ayrshare profile",
            capabilities={"active_platforms": d.get("activeSocialAccounts", [])},
        )
