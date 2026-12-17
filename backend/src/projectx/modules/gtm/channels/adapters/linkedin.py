"""LinkedIn Posts API: text, one or several images, a document (the swipeable PDF carousel) and video, as the
member or as a company page they administer (pages need LinkedIn's Community Management approval)."""

from __future__ import annotations

import asyncio
import re
from typing import Any
from urllib.parse import quote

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

# LinkedIn retires versions after about a year; the live value comes from settings (PX_LINKEDIN_API_VERSION).
API_VERSION = "202611"
VIDEO_PART = 4 * 1024 * 1024
_RESERVED = re.compile(r"([\\|{}@\[\]()<>*_~])")
_STRAY_HASH = re.compile(r"#(?!\w)|(?<=\w)#")


def little_text(text: str) -> str:
    """LinkedIn's "little" format: an unescaped bracket cuts the post off there. Hashtags stay hashtags."""
    return _STRAY_HASH.sub(r"\\#", _RESERVED.sub(r"\\\1", text))


class LinkedInAdapter:
    platform = "linkedin"
    API = "https://api.linkedin.com/rest"

    def _headers(self, ctx: AdapterContext) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {ctx.credentials['access_token']}",
            "LinkedIn-Version": str(ctx.settings.get("api_version") or API_VERSION),
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        }

    def _author(self, ctx: AdapterContext) -> str:
        return str(ctx.settings.get("organization_urn") or f"urn:li:person:{ctx.account_external_id}")

    async def _wait(self, ctx: AdapterContext, kind: str, urn: str) -> None:
        for _ in range(60):
            response = await ctx.http.get(f"{self.API}/{kind}/{quote(urn, safe='')}", headers=self._headers(ctx))
            if response.status_code in (401, 403, 404):
                return  # not allowed to look; the post itself will say if the file isn't ready
            raise_for_status(response, "LinkedIn")
            status = response.json().get("status")
            if status in (None, "AVAILABLE"):
                return
            if status == "PROCESSING_FAILED":
                raise PlatformRejected("LinkedIn couldn't process the file")
            await asyncio.sleep(2)
        raise AdapterError("LinkedIn is still processing the file", retry_after=120)

    async def _upload(self, ctx: AdapterContext, kind: str, media: dict[str, Any]) -> dict[str, Any]:
        data, mime = await ctx.read(media)
        wanted: dict[str, Any] = {"owner": self._author(ctx)}
        if kind == "videos":
            wanted |= {"fileSizeBytes": len(data), "uploadCaptions": False, "uploadThumbnail": False}
        started = await call(
            ctx,
            "POST",
            f"{self.API}/{kind}?action=initializeUpload",
            platform="LinkedIn",
            json={"initializeUploadRequest": wanted},
            headers=self._headers(ctx),
        )
        value = started.json()["value"]
        urn = str(value[{"images": "image", "documents": "document", "videos": "video"}[kind]])
        bearer = {"Authorization": f"Bearer {ctx.credentials['access_token']}"}
        if kind != "videos":
            await call(
                ctx,
                "PUT",
                value["uploadUrl"],
                platform="LinkedIn",
                content=data,
                headers={**bearer, "Content-Type": mime},
                timeout=300,
            )
        else:
            tags: list[str] = []
            for part in value["uploadInstructions"]:
                sent = await call(
                    ctx,
                    "PUT",
                    part["uploadUrl"],
                    platform="LinkedIn",
                    content=data[int(part["firstByte"]) : int(part["lastByte"]) + 1],
                    headers={"Content-Type": "application/octet-stream"},
                    timeout=300,
                )
                tags.append(sent.headers.get("etag", "").strip('"'))
            await call(
                ctx,
                "POST",
                f"{self.API}/videos?action=finalizeUpload",
                platform="LinkedIn",
                json={
                    "finalizeUploadRequest": {
                        "video": urn,
                        "uploadToken": value.get("uploadToken", ""),
                        "uploadedPartIds": tags,
                    }
                },
                headers=self._headers(ctx),
            )
        await self._wait(ctx, kind, urn)
        return {"urn": urn}

    async def _content(self, ctx: AdapterContext, req: PublishRequest) -> dict[str, Any] | None:
        title = (req.title or req.text.split("\n")[0] or "Post")[:200]
        if video := req.video:
            urn = (await remember(ctx, "video", lambda: self._upload(ctx, "videos", video)))["urn"]
            return {"media": {"title": title, "id": urn}}
        if document := req.document:
            urn = (await remember(ctx, "document", lambda: self._upload(ctx, "documents", document)))["urn"]
            return {"media": {"title": title, "id": urn}}
        images = []
        for n, m in enumerate(req.images[:20]):
            urn = (await remember(ctx, f"image{n}", lambda m=m: self._upload(ctx, "images", m)))["urn"]  # type: ignore[misc]
            images.append({"id": urn, "altText": str(m.get("alt_text") or title)[:4000]})
        if not images:
            return None
        return {"media": images[0]} if len(images) == 1 else {"multiImage": {"images": images}}

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        content = await self._content(ctx, req)
        body: dict[str, Any] = {
            "author": self._author(ctx),
            "commentary": little_text("\n\n".join([req.text, *req.thread])),
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        if content:
            body["content"] = content

        async def send() -> dict[str, Any]:
            response = await call(
                ctx,
                "POST",
                f"{self.API}/posts",
                platform="LinkedIn",
                creates=True,
                json=body,
                headers=self._headers(ctx),
            )
            return {"urn": response.headers.get("x-restli-id") or response.headers.get("x-linkedin-id") or ""}

        urn = (await once(ctx, "post", send))["urn"]
        if not urn:
            raise AdapterError("LinkedIn didn't return a post id", retryable=False)
        return PublishResult(external_id=urn, url=f"https://www.linkedin.com/feed/update/{urn}")

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool | None:
        response = await ctx.http.get(f"{self.API}/posts/{quote(external_id, safe='')}", headers=self._headers(ctx))
        if response.status_code == 404:
            return False
        # Reading a member's own post back needs a permission LinkedIn gives to few apps.
        return True if response.status_code == 200 else None

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        response = await ctx.http.delete(f"{self.API}/posts/{quote(external_id, safe='')}", headers=self._headers(ctx))
        if response.status_code != 404:
            raise_for_status(response, "LinkedIn")

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for urn in external_ids:
            response = await ctx.http.get(f"{self.API}/socialActions/{quote(urn, safe='')}", headers=self._headers(ctx))
            if response.status_code != 200:
                continue
            d = response.json()
            likes = float((d.get("likesSummary") or {}).get("totalLikes", 0))
            comments = float((d.get("commentsSummary") or {}).get("aggregatedTotalComments", 0))
            out[urn] = {"likes": likes, "comments": comments, "engagements": likes + comments}
        return out

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        response = await ctx.http.get(
            "https://api.linkedin.com/v2/userinfo",
            headers={"Authorization": f"Bearer {ctx.credentials['access_token']}"},
        )
        raise_for_status(response, "LinkedIn")
        d = response.json()
        return AccountInfo(external_id=str(d["sub"]), name=d.get("name", "LinkedIn"), avatar_url=d.get("picture"))

    async def pages(self, ctx: AdapterContext) -> list[AccountInfo]:
        """Company pages this member administers (needs the organisation permissions)."""
        response = await ctx.http.get(
            f"{self.API}/organizationAcls",
            params={"q": "roleAssignee", "role": "ADMINISTRATOR", "state": "APPROVED", "count": 50},
            headers=self._headers(ctx),
        )
        raise_for_status(response, "LinkedIn")
        out: list[AccountInfo] = []
        for row in response.json().get("elements") or []:
            urn = str(row.get("organization") or row.get("organizationTarget") or "")
            org_id = urn.rsplit(":", 1)[-1]
            if not org_id.isdigit():
                continue
            named = await ctx.http.get(f"{self.API}/organizations/{org_id}", headers=self._headers(ctx))
            d = named.json() if named.status_code == 200 else {}
            out.append(
                AccountInfo(
                    external_id=org_id,
                    name=d.get("localizedName") or f"Company page {org_id}",
                    handle=d.get("vanityName"),
                    capabilities={"company_page": True},
                )
            )
        return out
