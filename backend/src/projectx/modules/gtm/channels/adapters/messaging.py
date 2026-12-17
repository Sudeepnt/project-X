"""Telegram channels (Bot API) and Discord channels (webhooks). Both work instantly, no review."""

from __future__ import annotations

import json
from typing import Any

from projectx.modules.gtm.channels.adapters.base import (
    AccountInfo,
    AdapterContext,
    AdapterError,
    AuthExpired,
    PlatformRejected,
    PublishRequest,
    PublishResult,
    call,
    once,
    raise_for_status,
    split_text,
)

TELEGRAM_TEXT = 4096
TELEGRAM_CAPTION = 1024
TELEGRAM_METHOD = {
    "image": ("sendPhoto", "photo"),
    "video": ("sendVideo", "video"),
    "document": ("sendDocument", "document"),
}


def _name(index: int, mime: str) -> str:
    return f"file{index}.{mime.rsplit('/', 1)[-1].replace('jpeg', 'jpg').replace('quicktime', 'mov')}"


class TelegramAdapter:
    platform = "telegram"

    def _url(self, ctx: AdapterContext, method: str) -> str:
        return f"https://api.telegram.org/bot{ctx.credentials['bot_token']}/{method}"

    async def _call(
        self, ctx: AdapterContext, method: str, payload: dict[str, Any], files: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        url = self._url(ctx, method)
        creates = method.startswith("send")
        try:
            if files:
                response = await call(
                    ctx, "POST", url, platform="Telegram", creates=creates, data=payload, files=files, timeout=180
                )
            else:
                response = await call(ctx, "POST", url, platform="Telegram", creates=creates, json=payload)
        except AuthExpired:
            raise
        except PlatformRejected as exc:
            if "bot was kicked" in str(exc) or "not enough rights" in str(exc) or "need administrator" in str(exc):
                raise AuthExpired("Make the Telegram bot an admin of the channel again") from exc
            raise
        data = response.json() if response.content else {}
        if not data.get("ok"):
            raise AdapterError(f"Telegram: {data.get('description')}", retryable=False)
        result = data.get("result")
        return result if isinstance(result, dict) else {"value": result}

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        chat_id = ctx.settings["chat_id"]
        text = "\n\n".join([req.text, *req.thread]) if req.thread else req.text
        media = ([req.video] if req.video else []) or req.images[:10] or ([req.document] if req.document else [])
        first: int | None = None
        if media:
            caption = text if len(text) <= TELEGRAM_CAPTION else ""
            files = {}
            for n, m in enumerate(media):
                data, mime = await ctx.read(m)
                files[f"file{n}"] = (_name(n, mime), data, mime)
            if len(media) == 1:
                method, field = TELEGRAM_METHOD[media[0].get("kind", "image")]

                async def one() -> dict[str, Any]:
                    sent = await self._call(
                        ctx, method, {"chat_id": str(chat_id), "caption": caption}, {field: files["file0"]}
                    )
                    return {"id": sent["message_id"]}

                first = int((await once(ctx, "media", one))["id"])
            else:
                group = [
                    {"type": "photo", "media": f"attach://file{n}", **({"caption": caption} if n == 0 else {})}
                    for n in range(len(media))
                ]

                async def album() -> dict[str, Any]:
                    sent = await self._call(
                        ctx, "sendMediaGroup", {"chat_id": str(chat_id), "media": json.dumps(group)}, files
                    )
                    return {"id": sent["value"][0]["message_id"]}

                first = int((await once(ctx, "media", album))["id"])
            text = "" if caption else text  # too long for a caption: it follows as its own message
        if text or first is None:
            for n, part in enumerate(split_text(text, TELEGRAM_TEXT)):

                async def message(part: str = part) -> dict[str, Any]:
                    return {
                        "id": (await self._call(ctx, "sendMessage", {"chat_id": chat_id, "text": part}))["message_id"]
                    }

                message_id = int((await once(ctx, f"text{n}", message))["id"])
                first = first or message_id
        username = ctx.settings.get("username")
        return PublishResult(
            external_id=f"{chat_id}:{first}", url=f"https://t.me/{username}/{first}" if username else None
        )

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool | None:
        return None  # the Bot API can't read a channel message back

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        chat_id, message_id = external_id.rsplit(":", 1)
        await self._call(ctx, "deleteMessage", {"chat_id": chat_id, "message_id": int(message_id)})

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        return {}  # view counts are not exposed to bots

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        chat = await self._call(ctx, "getChat", {"chat_id": ctx.settings["chat_id"]})
        count = await self._call(ctx, "getChatMemberCount", {"chat_id": ctx.settings["chat_id"]})
        return AccountInfo(
            external_id=str(chat["id"]),
            name=str(chat.get("title") or chat.get("username") or "Channel"),
            handle=str(chat["username"]) if chat.get("username") else None,
            followers=int(str(count.get("value", 0) or 0)),
        )


class DiscordAdapter:
    platform = "discord"
    LIMIT = 2000

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult:
        content = "\n\n".join([req.text, *req.thread]) if req.thread else req.text
        files: dict[str, Any] = {}
        attachments = []
        for n, m in enumerate(req.media[:10]):
            data, mime = await ctx.read(m)
            files[f"files[{n}]"] = (_name(n, mime), data, mime)
            attachments.append({"id": n, "description": str(m.get("alt_text") or "")[:1024]})
        first: dict[str, Any] | None = None
        for n, part in enumerate(split_text(content, self.LIMIT)):
            body: dict[str, Any] = {"content": part, "allowed_mentions": {"parse": []}}

            async def send(n: int = n, body: dict[str, Any] = body) -> dict[str, Any]:
                kwargs: dict[str, Any] = {"json": body}
                if n == 0 and files:  # the pictures go with the first message
                    payload = {**body, "attachments": attachments}
                    kwargs = {"data": {"payload_json": json.dumps(payload)}, "files": files, "timeout": 180}
                try:
                    response = await call(
                        ctx,
                        "POST",
                        ctx.credentials["webhook_url"],
                        platform="Discord",
                        creates=True,
                        params={"wait": "true"},
                        **kwargs,
                    )
                except PlatformRejected as exc:
                    if "Unknown Webhook" in str(exc):
                        raise AuthExpired("The Discord webhook was deleted; add a new one") from exc
                    raise
                message = response.json()
                return {"id": str(message["id"]), "channel": str(message["channel_id"])}

            sent = await once(ctx, f"part{n}", send)
            first = first or sent
        assert first is not None
        guild = ctx.settings.get("guild_id")
        url = f"https://discord.com/channels/{guild}/{first['channel']}/{first['id']}" if guild else None
        return PublishResult(external_id=first["id"], url=url)

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool | None:
        response = await ctx.http.get(f"{ctx.credentials['webhook_url']}/messages/{external_id}")
        return response.status_code == 200

    async def delete(self, ctx: AdapterContext, external_id: str) -> None:
        response = await ctx.http.delete(f"{ctx.credentials['webhook_url']}/messages/{external_id}")
        if response.status_code != 404:
            raise_for_status(response, "Discord")

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]:
        return {}

    async def account_info(self, ctx: AdapterContext) -> AccountInfo:
        response = await ctx.http.get(ctx.credentials["webhook_url"])
        raise_for_status(response, "Discord")
        hook = response.json()
        return AccountInfo(
            external_id=str(hook["channel_id"]),
            name=hook.get("name") or "Discord channel",
            capabilities={"guild_id": hook.get("guild_id")},
        )
