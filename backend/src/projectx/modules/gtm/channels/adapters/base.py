"""The adapter interface every platform implements, the errors it may raise, and the two rules all of them share:

- Something public is created at most once, across retries, timeouts and crashes (``once``). The progress is saved
  before and after the call, so a later attempt knows whether an earlier one may already have posted.
- Media is never dropped silently: an adapter either posts what it was given or says it can't.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

Loader = Callable[[dict[str, Any]], Awaitable[tuple[bytes, str]]]


@dataclass
class PublishRequest:
    platform: str
    format: str
    text: str
    title: str | None = None
    thread: list[str] = field(default_factory=list)
    # [{"url": ..., "kind": "image"|"video"|"document", "alt_text": ...}]
    media: list[dict[str, Any]] = field(default_factory=list)
    ai_label: str = "none"
    idempotency_key: str = ""

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [m for m in self.media if m.get("kind", "image") == kind]

    @property
    def images(self) -> list[dict[str, Any]]:
        return self.of("image")

    @property
    def video(self) -> dict[str, Any] | None:
        return next(iter(self.of("video")), None)

    @property
    def document(self) -> dict[str, Any] | None:
        return next(iter(self.of("document")), None)


@dataclass
class PublishResult:
    external_id: str
    url: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class AccountInfo:
    external_id: str
    name: str
    handle: str | None = None
    avatar_url: str | None = None
    followers: int | None = None
    capabilities: dict[str, Any] = field(default_factory=dict)


@dataclass
class AdapterContext:
    http: httpx.AsyncClient
    credentials: dict[str, Any]
    account_external_id: str
    settings: dict[str, Any]
    business_id: str
    followers: int = 0
    load: Loader | None = None  # reads a media entry's bytes (our own files, or a public link through the guard)
    progress: dict[str, Any] = field(default_factory=dict)  # what earlier attempts at this post already did
    persist: Callable[[dict[str, Any]], Awaitable[None]] | None = None

    async def save(self, **changes: Any) -> None:
        self.progress.update(changes)
        if self.persist is not None:
            await self.persist(dict(self.progress))

    async def read(self, media: dict[str, Any]) -> tuple[bytes, str]:
        if self.load is None:
            raise PlatformRejected("The media file could not be read")
        return await self.load(media)


class AdapterError(Exception):
    """A platform call failed. `retryable` tells the publisher whether trying again can help."""

    def __init__(self, message: str, *, retryable: bool = True, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class AuthExpired(AdapterError):
    def __init__(self, message: str = "The connection expired; reconnect the account") -> None:
        super().__init__(message, retryable=False)


class PlatformRejected(AdapterError):
    """The platform refused the content itself (policy, spec): retrying the same content won't help."""

    def __init__(self, message: str) -> None:
        super().__init__(message, retryable=False)


class OutcomeUnknown(AdapterError):
    """The platform never answered a call that may have posted. Sending again could post twice, so a person looks."""

    def __init__(self, message: str) -> None:
        super().__init__(message, retryable=False)


class Adapter(Protocol):
    platform: str

    async def publish(self, ctx: AdapterContext, req: PublishRequest) -> PublishResult: ...

    async def verify(self, ctx: AdapterContext, external_id: str) -> bool | None:
        """Is it live? None: the platform doesn't let us read it back, so nobody may claim it was checked."""
        ...

    async def delete(self, ctx: AdapterContext, external_id: str) -> None: ...

    async def metrics(self, ctx: AdapterContext, external_ids: list[str]) -> dict[str, dict[str, float]]: ...

    async def account_info(self, ctx: AdapterContext) -> AccountInfo: ...


# Meta's error codes: the access token is dead, and "slow down".
_META_AUTH = {102, 190, 463, 467}
_META_RATE = {4, 17, 32, 613, 80001, 80002, 80006}


def _error_code(response: httpx.Response) -> tuple[int | None, bool]:
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        return None, False
    if not isinstance(error, dict):
        return None, False
    code = error.get("code")
    return (code if isinstance(code, int) else None), bool(error.get("is_transient"))


def raise_for_status(response: httpx.Response, platform: str) -> None:
    """Map HTTP failures to adapter errors in one place."""
    if response.status_code < 400:
        return
    detail = response.text[:300]
    code, transient = _error_code(response)
    retry = response.headers.get("retry-after")
    wait = float(retry) if retry and retry.isdigit() else 900.0
    if code in _META_RATE or response.status_code == 429:
        raise AdapterError(f"{platform} rate limit", retry_after=wait)
    if (
        code in _META_AUTH
        or response.status_code == 401
        or (response.status_code == 403 and "token" in detail.lower() and code is None)
    ):
        raise AuthExpired(f"{platform}: {detail}")
    if response.status_code == 402:
        raise PlatformRejected(f"{platform} says the account is out of API credit: {detail}")
    if response.status_code == 426:
        raise PlatformRejected(f"{platform} has retired the API version in use; update it in settings: {detail}")
    if response.status_code >= 500 or transient:
        raise AdapterError(f"{platform} is having trouble ({response.status_code})")
    raise PlatformRejected(f"{platform} refused it ({response.status_code}): {detail}")


async def call(
    ctx: AdapterContext, method: str, url: str, *, platform: str, creates: bool = False, **kwargs: Any
) -> httpx.Response:
    """One request to a platform. `creates`: this call makes something public, so no answer means we don't know."""
    try:
        response = await ctx.http.request(method, url, **kwargs)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:  # nothing was sent
        raise AdapterError(f"Couldn't reach {platform}", retry_after=60) from exc
    except httpx.TransportError as exc:
        if creates:
            raise OutcomeUnknown(f"{platform} didn't answer; the post may or may not be live") from exc
        raise AdapterError(f"{platform} didn't answer in time", retry_after=60) from exc
    if creates and response.status_code in (502, 504):
        raise OutcomeUnknown(f"{platform} answered {response.status_code}; the post may or may not be live")
    raise_for_status(response, platform)
    return response


Step = Callable[[], Awaitable[dict[str, Any]]]


async def remember(ctx: AdapterContext, step: str, do: Step) -> dict[str, Any]:
    """A private step (an upload, a draft container) whose result later attempts reuse."""
    done: dict[str, Any] = ctx.progress.get("done") or {}
    if step in done:
        return dict(done[step])
    result = await do()
    await ctx.save(done={**(ctx.progress.get("done") or {}), step: result})
    return result


async def forget(ctx: AdapterContext, *steps: str) -> None:
    done = {k: v for k, v in (ctx.progress.get("done") or {}).items() if k not in steps}
    await ctx.save(done=done)


async def once(
    ctx: AdapterContext, step: str, send: Step, *, find: Callable[[], Awaitable[dict[str, Any] | None]] | None = None
) -> dict[str, Any]:
    """Run a step that creates something public at most once.

    If an earlier attempt sent it and never heard back, `find` looks on the platform for it: found means done,
    not found means it is safe to send. Without a `find`, nobody can tell, so a person decides."""
    done: dict[str, Any] = ctx.progress.get("done") or {}
    if step in done:
        return dict(done[step])
    if ctx.progress.get("sending") == step:
        if find is None:
            raise OutcomeUnknown("An earlier try was cut off; the post may or may not be live")
        found = await find()
        if found is not None:
            await ctx.save(done={**done, step: found}, sending=None)
            return found
    await ctx.save(sending=step)
    try:
        result = await send()
    except OutcomeUnknown as exc:
        if find is None:
            raise
        raise AdapterError(str(exc), retry_after=30) from exc  # the next attempt looks before it sends
    except AdapterError:
        await ctx.save(sending=None)  # a clear answer: nothing was posted
        raise
    await ctx.save(done={**(ctx.progress.get("done") or {}), step: result}, sending=None)
    return result


_LOCAL = re.compile(r"^(localhost|127\.|0\.0\.0\.0|10\.|192\.168\.|\[?::1)|\.(local|internal)$")


def public_url(media: dict[str, Any], platform: str) -> str:
    """For platforms that fetch the file themselves: it must be reachable from the internet."""
    url = str(media.get("url") or "")
    if not url.startswith(("http://", "https://")) or _LOCAL.search(urlsplit(url).hostname or ""):
        raise PlatformRejected(
            f"{platform} downloads the file itself, so it needs a public address. "
            "Set PX_BASE_URL to your public https address (or use S3 storage)."
        )
    return url


def split_text(text: str, limit: int) -> list[str]:
    """Cut long text at paragraph, sentence or word breaks; nothing is lost."""
    parts: list[str] = []
    rest = text.strip()
    while len(rest) > limit:
        window = rest[: limit + 1]
        cut = max(window.rfind("\n\n"), window.rfind("\n"), window.rfind(". ") + 1)
        if cut < limit // 2:
            cut = max(cut, window.rfind(" "))
        if cut <= 0:
            cut = limit
        parts.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest or not parts:
        parts.append(rest)
    return parts
