"""Meta: Facebook Pages, Instagram (professional accounts) and Threads, through the Graph APIs.
All three need Meta app review before posting for customers (accounts added as app roles can
post during development)."""

from __future__ import annotations

import asyncio
import re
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

GRAPH_VERSION = "v27.0"  # the live value comes from settings (PX_META_GRAPH_VERSION)
_URL = re.compile(r"https?://[^\s<>\"')]+")


def _graph(ctx: AdapterContext) -> str:
    return f"https://graph.facebook.com/{ctx.settings.get('graph_version', GRAPH_VERSION)}"


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


class FacebookPageAdapter:
    platform = "facebook"

    async def _post(self, ctx: AdapterContext, edge: str, *, creates: bool = False, **data: Any) -> dict[str, Any]:
        response = await call(
            ctx,
            "POST",
            f"{_graph(ctx)}/{ctx.account_external_id}/{edge}",
            platform="Facebook",
            creates=creates,
            data={**data, "access_token": ctx.credentials["page_access_token"]},
        )
        body: dict[str, Any] = response.json()
        return body

    async def _find(self, ctx: AdapterContext, req: PublishRequest) -> dict[str, Any] | None:
        response = await call(
            ctx,
            "GET",
            f"{_graph(ctx)}/{ctx.account_external_id}/feed",
            platform="Facebook",
            params={"fields": "id,message", "limit": 10, "access_token": ctx.credentials["page_access_token"]},
        )
        wanted = " ".join(req.text.split())
        for row in response.json().get("data") or []:
            if wanted and " ".join(str(row.get("message", "")).split()) == wanted:
                return {"id": str(row["id"])}
        return None

    async def _reel(self, ctx: AdapterContext, req: PublishRequest, url: str) -> dict[str, Any]:
        """Reels: open an upload, let Meta fetch the file, wait until it is ready, then publish it."""
        token = ctx.credentials["page_access_token"]

        async def upload() -> dict[str, Any]:
            video_id = str((await self._post(ctx, "video_reels", upload_phase="start"))["video_id"])
            await call(
                ctx,
                "POST",
                f"https://rupload.facebook.com/video-upload/{_graph(ctx).rsplit('/', 1)[-1]}/{video_id}",
                platform="Facebook",
                headers={"Authorization": f"OAuth {token}", "file_url": url},
                timeout=180,
            )
            return {"id": video_id}

        video_id = (await remember(ctx, "reel", upload))["id"]

        async def status() -> str:
            response = await call(
                ctx,
                "GET",
                f"{_graph(ctx)}/{video_id}",
                platform="Facebook",
                params={"fields": "status", "access_token": token},
            )
            return str((response.json().get("status") or {}).get("video_status") or "")

        for _ in range(60):
            state = await status()
            if state in ("ready", "upload_complete"):
                break
            if state in ("error", "upload_failed", "expired"):
                await forget(ctx, "reel")
                raise PlatformRejected(f"Facebook couldn't process the video ({state})")
            await asyncio.sleep(3)
        else:
            raise AdapterError("Facebook is still processing the video", retry_after=120)

        async def finish() -> dict[str, Any]:
            extra = {"is_ai_generated": "true"} if req.ai_label == "api_flag" else {}
            await self._post(
                ctx,
                "video_reels",
                creates=True,
                video_id=video_id,
                upload_phase="finish",
                video_state="PUBLISHED",
                description=req.text,
                **extra,
            )
            return {"id": video_id}

        async def already() -> dict[str, Any] | None:
            response = await call(
                ctx,
                "GET",
                f"{_graph(ctx)}/{video_id}",
                platform="Facebook",
                params={"fields": "published", "access_token": token},
            )
            return {"id": video_id} if response.json().get("published") else None

        return await once(ctx, "post", finish, find=already)

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        if req.document and not (req.images or req.video):
            raise PlatformRejected("Facebook pages can't post documents; use images instead")
        text = "\n\n".join([req.text, *req.thread])

        async def find() -> dict[str, Any] | None:
            return await self._find(ctx, req)

        if req.video:
            url = public_url(req.video, "Facebook")
            if req.format == "vertical_video":
                done = await self._reel(ctx, req, url)
                return PublishResult(external_id=done["id"], url=f"https://www.facebook.com/reel/{done['id']}")

            async def video() -> dict[str, Any]:
                return await self._post(
                    ctx, "videos", creates=True, file_url=url, description=text, title=(req.title or "")[:250]
                )

            done = await once(ctx, "post", video)
        elif len(req.images) > 1:
            attached: dict[str, str] = {}
            for n, m in enumerate(req.images[:10]):
                link = public_url(m, "Facebook")
                photo = await remember(
                    ctx,
                    f"photo{n}",
                    lambda link=link: self._post(ctx, "photos", url=link, published="false"),  # type: ignore[misc]
                )
                attached[f"attached_media[{n}]"] = f'{{"media_fbid":"{photo["id"]}"}}'
            done = await once(
                ctx, "post", lambda: self._post(ctx, "feed", creates=True, message=text, **attached), find=find
            )
        elif req.images:
            link = public_url(req.images[0], "Facebook")
            done = await once(
                ctx, "post", lambda: self._post(ctx, "photos", creates=True, url=link, caption=text), find=find
            )
        else:
            found = _URL.search(text)
            extra = {"link": found.group(0).rstrip(".,;:!?")} if found else {}  # shows the link's preview card
            done = await once(
                ctx, "post", lambda: self._post(ctx, "feed", creates=True, message=text, **extra), find=find
            )
        post_id = str(done.get("post_id") or done["id"])
        return PublishResult(external_id=post_id, url=f"https://www.facebook.com/{post_id}")

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool:
        response = await ctx.http.get(
            f"{_graph(ctx)}/{external_id}",
            params={"fields": "id", "access_token": ctx.credentials["page_access_token"]},
        )
        return response.status_code == 200

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        response = await ctx.http.delete(
            f"{_graph(ctx)}/{external_id}", params={"access_token": ctx.credentials["page_access_token"]}
        )
        raise_for_status(response, "Facebook")

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for external_id in external_ids:
            # Page posts are "page_post"; a reel or video is a bare id and has likes instead of reactions.
            kind = "shares,reactions" if "_" in external_id else "likes"
            fields = f"comments.summary(true).limit(0),{kind}.summary(true).limit(0)"
            response = await ctx.http.get(
                f"{_graph(ctx)}/{external_id}",
                params={"fields": fields, "access_token": ctx.credentials["page_access_token"]},
            )
            if response.status_code != 200:
                continue
            d = response.json()
            likes = _num((d.get("reactions") or d.get("likes") or {}).get("summary", {}).get("total_count"))
            comments = _num((d.get("comments") or {}).get("summary", {}).get("total_count"))
            shares = _num((d.get("shares") or {}).get("count"))
            out[external_id] = {
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "engagements": likes + comments + shares,
            }
        return out

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        response = await ctx.http.get(
            f"{_graph(ctx)}/{ctx.account_external_id}",
            params={"fields": "id,name,followers_count,picture", "access_token": ctx.credentials["page_access_token"]},
        )
        raise_for_status(response, "Facebook")
        d = response.json()
        return AccountInfo(
            external_id=str(d["id"]),
            name=d.get("name", "Page"),
            followers=d.get("followers_count"),
            avatar_url=((d.get("picture") or {}).get("data") or {}).get("url"),
        )


class InstagramAdapter:
    platform = "instagram"

    async def _container(self, ctx: AdapterContext, params: dict[str, Any]) -> dict[str, Any]:
        response = await call(
            ctx,
            "POST",
            f"{_graph(ctx)}/{ctx.account_external_id}/media",
            platform="Instagram",
            data={**params, "access_token": ctx.credentials["access_token"]},
        )
        return {"id": str(response.json()["id"])}

    async def _state(self, ctx: AdapterContext, container_id: str) -> str:
        response = await call(
            ctx,
            "GET",
            f"{_graph(ctx)}/{container_id}",
            platform="Instagram",
            params={"fields": "status_code", "access_token": ctx.credentials["access_token"]},
        )
        return str(response.json().get("status_code") or "")

    async def _wait_ready(
        self, ctx: AdapterContext, container_id: str, steps: list[str], *, attempts: int = 60
    ) -> None:
        for _ in range(attempts):
            status = await self._state(ctx, container_id)
            if status in ("FINISHED", "PUBLISHED"):
                return
            if status in ("ERROR", "EXPIRED"):
                await forget(ctx, *steps)
                if status == "EXPIRED":
                    raise AdapterError("Instagram's draft expired; starting again", retry_after=5)
                raise PlatformRejected("Instagram couldn't process the media")
            await asyncio.sleep(3)
        raise AdapterError("Instagram is still processing the media", retry_after=120)

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        media = [m for m in req.media if m.get("kind", "image") in ("image", "video")]
        if not media:
            raise PlatformRejected("Instagram posts need an image or a video")
        caption = "\n\n".join([req.text, *req.thread]) if req.format != "carousel" else req.text
        label = {"is_ai_generated": "true"} if req.ai_label == "api_flag" else {}
        steps: list[str] = ["container"]
        if len(media) > 1 and req.format != "story":
            children = []
            for n, m in enumerate(media[:10]):
                video = m.get("kind") == "video"
                params = {
                    "video_url" if video else "image_url": public_url(m, "Instagram"),
                    "is_carousel_item": "true",
                    **({"media_type": "VIDEO"} if video else {}),
                    **({"alt_text": str(m["alt_text"])[:1000]} if m.get("alt_text") and not video else {}),
                }
                steps.append(f"child{n}")
                child = await remember(ctx, f"child{n}", lambda params=params: self._container(ctx, params))  # type: ignore[misc]
                children.append(child["id"])
            for child_id in children:
                await self._wait_ready(ctx, child_id, steps)
            wanted = {"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption, **label}
        elif media[0].get("kind") == "video":
            story = req.format == "story"
            wanted = {
                "media_type": "STORIES" if story else "REELS",
                "video_url": public_url(media[0], "Instagram"),
                **({} if story else {"caption": caption, **label}),
            }
        else:
            wanted = {"image_url": public_url(media[0], "Instagram")}
            if req.format == "story":
                wanted["media_type"] = "STORIES"
            else:
                wanted |= {"caption": caption, **label}
                if alt := media[0].get("alt_text"):
                    wanted["alt_text"] = str(alt)[:1000]
        container = (await remember(ctx, "container", lambda: self._container(ctx, wanted)))["id"]
        await self._wait_ready(ctx, container, steps)

        async def send() -> dict[str, Any]:
            response = await call(
                ctx,
                "POST",
                f"{_graph(ctx)}/{ctx.account_external_id}/media_publish",
                platform="Instagram",
                creates=True,
                data={"creation_id": container, "access_token": ctx.credentials["access_token"]},
            )
            return {"id": str(response.json()["id"])}

        async def find() -> dict[str, Any] | None:
            if await self._state(ctx, container) != "PUBLISHED":
                return None
            response = await call(
                ctx,
                "GET",
                f"{_graph(ctx)}/{ctx.account_external_id}/media",
                platform="Instagram",
                params={"fields": "id", "limit": 1, "access_token": ctx.credentials["access_token"]},
            )
            rows = response.json().get("data") or []
            return {"id": str(rows[0]["id"])} if rows else None

        media_id = (await once(ctx, "post", send, find=find))["id"]
        link = await ctx.http.get(
            f"{_graph(ctx)}/{media_id}", params={"fields": "permalink", "access_token": ctx.credentials["access_token"]}
        )
        url = link.json().get("permalink") if link.status_code == 200 else None
        return PublishResult(external_id=media_id, url=url)

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool:
        response = await ctx.http.get(
            f"{_graph(ctx)}/{external_id}",
            params={"fields": "id,permalink", "access_token": ctx.credentials["access_token"]},
        )
        return response.status_code == 200

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        response = await ctx.http.delete(
            f"{_graph(ctx)}/{external_id}", params={"access_token": ctx.credentials["access_token"]}
        )
        if response.status_code >= 400:
            raise PlatformRejected("Instagram didn't allow deleting this post through the API; delete it in the app")

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for external_id in external_ids:
            response = await ctx.http.get(
                f"{_graph(ctx)}/{external_id}/insights",
                params={
                    "metric": "reach,likes,comments,shares,saved,total_interactions,views",
                    "access_token": ctx.credentials["access_token"],
                },
            )
            if response.status_code != 200:
                continue
            values = {
                row["name"]: _num((row.get("values") or [{}])[0].get("value"))
                for row in response.json().get("data", [])
            }
            out[external_id] = {
                "reach": values.get("reach", 0),
                "impressions": values.get("views", 0),
                "likes": values.get("likes", 0),
                "comments": values.get("comments", 0),
                "shares": values.get("shares", 0),
                "saves": values.get("saved", 0),
                "engagements": values.get("total_interactions", 0),
            }
        return out

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        response = await ctx.http.get(
            f"{_graph(ctx)}/{ctx.account_external_id}",
            params={
                "fields": "id,username,name,followers_count,profile_picture_url",
                "access_token": ctx.credentials["access_token"],
            },
        )
        raise_for_status(response, "Instagram")
        d = response.json()
        return AccountInfo(
            external_id=str(d["id"]),
            name=d.get("name") or d.get("username", "Instagram"),
            handle=d.get("username"),
            followers=d.get("followers_count"),
            avatar_url=d.get("profile_picture_url"),
        )


class ThreadsAdapter:
    platform = "threads"
    API = "https://graph.threads.com/v1.0"

    async def _container(self, ctx: AdapterContext, params: dict[str, Any]) -> dict[str, Any]:
        response = await call(
            ctx,
            "POST",
            f"{self.API}/{ctx.account_external_id}/threads",
            platform="Threads",
            data={**params, "access_token": ctx.credentials["access_token"]},
        )
        return {"id": str(response.json()["id"])}

    async def _wait_ready(self, ctx: AdapterContext, container_id: str, *steps: str) -> None:
        for _ in range(60):
            response = await call(
                ctx,
                "GET",
                f"{self.API}/{container_id}",
                platform="Threads",
                params={"fields": "status,error_message", "access_token": ctx.credentials["access_token"]},
            )
            body = response.json()
            if body.get("status") in ("FINISHED", "PUBLISHED"):
                return
            if body.get("status") in ("ERROR", "EXPIRED"):
                await forget(ctx, *steps)
                raise PlatformRejected(f"Threads couldn't process it: {body.get('error_message') or body['status']}")
            await asyncio.sleep(2)
        raise AdapterError("Threads is still processing the media", retry_after=120)

    async def _release(self, ctx: AdapterContext, container_id: str, step: str) -> str:
        async def send() -> dict[str, Any]:
            response = await call(
                ctx,
                "POST",
                f"{self.API}/{ctx.account_external_id}/threads_publish",
                platform="Threads",
                creates=True,
                data={"creation_id": container_id, "access_token": ctx.credentials["access_token"]},
            )
            return {"id": str(response.json()["id"])}

        async def again() -> dict[str, Any] | None:
            return None  # publishing the same draft twice returns the same post, so sending again is safe

        return str((await once(ctx, step, send, find=again))["id"])

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        token = ctx.credentials["access_token"]
        media = [m for m in req.media if m.get("kind", "image") in ("image", "video")]
        label = {"is_made_with_ai": "true"} if req.ai_label == "api_flag" else {}

        def entry(m: dict[str, Any]) -> dict[str, Any]:
            video = m.get("kind") == "video"
            out = {
                "media_type": "VIDEO" if video else "IMAGE",
                "video_url" if video else "image_url": public_url(m, "Threads"),
            }
            if m.get("alt_text"):
                out["alt_text"] = str(m["alt_text"])[:1000]
            return out

        steps = ["container"]
        if len(media) > 1:
            children = []
            for n, m in enumerate(media[:20]):
                steps.append(f"child{n}")
                params = {**entry(m), "is_carousel_item": "true"}
                child = await remember(ctx, f"child{n}", lambda params=params: self._container(ctx, params))  # type: ignore[misc]
                children.append(child["id"])
            for child_id in children:
                await self._wait_ready(ctx, child_id, *steps)
            wanted = {"media_type": "CAROUSEL", "children": ",".join(children), "text": req.text, **label}
        elif media:
            wanted = {**entry(media[0]), "text": req.text, **label}
        else:
            wanted = {"media_type": "TEXT", "text": req.text, **label}
        container = (await remember(ctx, "container", lambda: self._container(ctx, wanted)))["id"]
        await self._wait_ready(ctx, container, *steps)
        thread_id = previous = await self._release(ctx, container, "part0")
        for n, part in enumerate(req.thread, start=1):
            reply = {"media_type": "TEXT", "text": part, "reply_to_id": previous}
            step = f"reply{n}"
            draft = (await remember(ctx, step, lambda reply=reply: self._container(ctx, reply)))["id"]  # type: ignore[misc]
            await self._wait_ready(ctx, draft, step)
            previous = await self._release(ctx, draft, f"part{n}")
        link = await ctx.http.get(f"{self.API}/{thread_id}", params={"fields": "permalink", "access_token": token})
        return PublishResult(
            external_id=thread_id, url=link.json().get("permalink") if link.status_code == 200 else None
        )

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool:
        response = await ctx.http.get(
            f"{self.API}/{external_id}", params={"fields": "id", "access_token": ctx.credentials["access_token"]}
        )
        return response.status_code == 200

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        response = await ctx.http.delete(
            f"{self.API}/{external_id}", params={"access_token": ctx.credentials["access_token"]}
        )
        raise_for_status(response, "Threads")

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for external_id in external_ids:
            response = await ctx.http.get(
                f"{self.API}/{external_id}/insights",
                params={
                    "metric": "views,likes,replies,reposts,quotes",
                    "access_token": ctx.credentials["access_token"],
                },
            )
            if response.status_code != 200:
                continue
            v = {
                row["name"]: _num((row.get("values") or [{}])[0].get("value"))
                for row in response.json().get("data", [])
            }
            engagements = v.get("likes", 0) + v.get("replies", 0) + v.get("reposts", 0) + v.get("quotes", 0)
            out[external_id] = {
                "impressions": v.get("views", 0),
                "reach": v.get("views", 0),
                "likes": v.get("likes", 0),
                "comments": v.get("replies", 0),
                "shares": v.get("reposts", 0) + v.get("quotes", 0),
                "engagements": engagements,
            }
        return out

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        response = await ctx.http.get(
            f"{self.API}/me",
            params={
                "fields": "id,username,name,threads_profile_picture_url",
                "access_token": ctx.credentials["access_token"],
            },
        )
        raise_for_status(response, "Threads")
        d = response.json()
        return AccountInfo(
            external_id=str(d["id"]),
            name=d.get("name") or d.get("username", "Threads"),
            handle=d.get("username"),
            avatar_url=d.get("threads_profile_picture_url"),
        )
