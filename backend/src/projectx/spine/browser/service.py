"""The browser agent: where no connector exists, use the website like a person (blueprint §6 and §9).

Safety comes from code, not from the model:

- A script is fixed steps (go to, fill, click, select, wait, read, expect, screenshot), written once and reviewed:
  a playbook, not improvisation. Text read from a page is information, never an instruction.
- Only the script's allowed sites. Any page that lands elsewhere, or on a private network, stops the run.
- Credentials come from the vault at the moment of use (`{"secret": "password"}` names a field). They are never
  logged, never returned, and never seen by a model; every borrow is recorded.
- The policy engine decides. A script the founder marked read-only runs as `spine.browser.read`; anything else is
  `spine.browser.submit`, a one-way door that always waits for a person.
- The verifier is the script's own `expect` steps: a run is done only if the page shows what it should.

Playwright drives a real Chromium where it is installed (`uv pip install playwright && playwright install
chromium`); without it, runs fail with that message and nothing else happens.
"""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Callable
from typing import Any, Protocol
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.kernel.words import count
from projectx.services import Services
from projectx.spine.browser.models import BrowserRun, BrowserScript
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.jobs.registry import PermanentFailure
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.safe_fetch import is_public_address

MAX_STEPS = 60
STEP_TYPES = ("goto", "fill", "click", "select", "wait", "read", "expect", "screenshot")

READ = register_action(
    ActionType(
        key="spine.browser.read",
        module="admin",
        pack="spine.browser",
        title="Read from a website with no connector",
        description="Run a read-only browser script: sign in, read figures or download a statement.",
        default_level=Level.ASK_FIRST,
        max_level=Level.RUN,
        reversible=True,
        undo="Reading changes nothing, so there's nothing to undo.",
    )
)
SUBMIT = register_action(
    ActionType(
        key="spine.browser.submit",
        module="admin",
        pack="spine.browser",
        title="Submit on a website with no connector",
        description="Run a browser script that changes something on another website (a form, an order, a filing).",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
    )
)


class BrowserRan(EventData):
    run_id: str
    script_id: str
    status: str
    steps: int


register_event("spine.browser.ran", "A browser script ran on a website with no connector", BrowserRan)


class Driver(Protocol):
    async def goto(self, url: str) -> None: ...
    async def fill(self, selector: str, value: str) -> None: ...
    async def click(self, selector: str) -> None: ...
    async def select(self, selector: str, value: str) -> None: ...
    async def wait(self, selector: str, timeout_ms: int) -> None: ...
    async def text(self, selector: str) -> str: ...
    async def content(self) -> str: ...
    async def screenshot(self) -> bytes: ...
    def url(self) -> str: ...
    async def close(self) -> None: ...


class PlaywrightDriver:
    """A headless Chromium. Navigations to hosts outside the script's list, and any request to a private network,
    are aborted by the browser itself."""

    def __init__(self, allowed_hosts: list[str]) -> None:
        self._allowed = allowed_hosts
        self._pw: Any = None
        self._browser: Any = None
        self._page: Any = None

    async def start(self) -> None:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise PermanentFailure(
                "The browser agent isn't installed on this server. Run: uv pip install playwright && "
                "playwright install chromium"
            ) from None
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=True)
        context = await self._browser.new_context(accept_downloads=False)
        self._page = await context.new_page()

        async def guard(route: Any) -> None:
            req = route.request
            host = urlsplit(req.url).hostname or ""
            if _private(host) or (req.is_navigation_request() and not host_allowed(host, self._allowed)):
                await route.abort()
            else:
                await route.continue_()

        await self._page.route("**/*", guard)

    async def goto(self, url: str) -> None:
        await self._page.goto(url, wait_until="domcontentloaded", timeout=30_000)

    async def fill(self, selector: str, value: str) -> None:
        await self._page.fill(selector, value, timeout=15_000)

    async def click(self, selector: str) -> None:
        await self._page.click(selector, timeout=15_000)
        await self._page.wait_for_load_state("domcontentloaded")

    async def select(self, selector: str, value: str) -> None:
        await self._page.select_option(selector, value, timeout=15_000)

    async def wait(self, selector: str, timeout_ms: int) -> None:
        await self._page.wait_for_selector(selector, timeout=timeout_ms)

    async def text(self, selector: str) -> str:
        return str(await self._page.inner_text(selector, timeout=15_000))

    async def content(self) -> str:
        return str(await self._page.inner_text("body"))

    async def screenshot(self) -> bytes:
        return bytes(await self._page.screenshot(full_page=True))

    def url(self) -> str:
        return str(self._page.url)

    async def close(self) -> None:
        if self._browser is not None:
            await self._browser.close()
        if self._pw is not None:
            await self._pw.stop()


async def _playwright(allowed: list[str]) -> Driver:
    d = PlaywrightDriver(allowed)
    await d.start()
    return d


DRIVER: Callable[[list[str]], Any] = _playwright  # tests swap in a scripted fake


def _private(host: str) -> bool:
    try:
        return not is_public_address(host)
    except ValueError:
        return host in ("localhost",) or host.endswith((".local", ".internal", ".localhost"))


def host_allowed(host: str, allowed: list[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == a or host.endswith("." + a) for a in allowed)


def check_script(allowed_hosts: list[str], steps: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    hosts = sorted({h.strip().lower().rstrip(".") for h in allowed_hosts if h.strip()})
    if not hosts:
        raise ValidationFailed("List the sites this script may use, e.g. gst.gov.in")
    if any(_private(h) for h in hosts):
        raise ValidationFailed("Scripts can't use private or local addresses")
    if not steps or len(steps) > MAX_STEPS:
        raise ValidationFailed(f"A script has 1 to {MAX_STEPS} steps")
    if steps[0].get("do") != "goto":
        raise ValidationFailed("A script starts by going to a page")
    clean: list[dict[str, Any]] = []
    for i, step in enumerate(steps, start=1):
        do = step.get("do")
        if do not in STEP_TYPES:
            raise ValidationFailed(f"Step {i}: 'do' is one of {', '.join(STEP_TYPES)}")
        if do == "goto":
            parts = urlsplit(str(step.get("url", "")))
            if parts.scheme != "https" or not parts.hostname or not host_allowed(parts.hostname, hosts):
                raise ValidationFailed(f"Step {i}: go only to https pages on the allowed sites")
        if do in ("fill", "click", "select", "wait", "read") and not step.get("selector"):
            raise ValidationFailed(f"Step {i}: needs a selector")
        if do in ("fill", "select") and ("value" in step) == ("secret" in step):
            raise ValidationFailed(f"Step {i}: give either a value or the name of a secret field")
        if do in ("read", "screenshot") and not step.get("as"):
            raise ValidationFailed(f"Step {i}: name what it reads with 'as'")
        if do == "expect" and not step.get("text"):
            raise ValidationFailed(f"Step {i}: say what text the page must show")
        clean.append({k: v for k, v in step.items() if k in ("do", "url", "selector", "value", "secret", "as", "text")})
    return hosts, clean


async def queue_run(session: AsyncSession, business_id: uuid.UUID, script: BrowserScript) -> tuple[BrowserRun, Any]:
    """The policy engine decides whether this runs now or waits for a person."""
    from projectx.spine.decisions.service import Proposal, propose

    run = BrowserRun(business_id=business_id, script_id=script.id)
    session.add(run)
    await session.flush()
    action = READ if script.read_only else SUBMIT
    out = await propose(
        session,
        business_id,
        Proposal(
            action_type=action.key,
            title=f"On a website: {script.name}"[:200],
            summary=f"{count(len(script.steps), 'step')} on {', '.join(script.allowed_hosts)}.",
            payload={"script_id": str(script.id), "run_id": str(run.id)},
            preview={"steps": [_describe(s) for s in script.steps]},
            subject=("browser_run", run.id),
            requested_by="pack:spine.browser",
        ),
    )
    run.decision_id = out.decision_id
    if out.status in ("blocked", "shadow"):
        run.status = out.status  # it will never run, so it must not sit as "waiting"
    return run, out


# The ways the screen describes a spot on a page (web/src/hubs/extras/steps.ts), read back into words for the card.
_SPOTS = (
    (re.compile(r"""^xpath=//\*\[@id=//label\[contains\(normalize-space\(\.\),(["'])(.*?)\1\)\]"""), "“{}”"),
    (
        re.compile(r"""^xpath=\(//\*\[contains\(normalize-space\(text\(\)\),(["'])(.*?)\1\)\]"""),
        "what is written next to “{}”",
    ),
    (re.compile(r"""^text=(["'])(.*)\1$"""), "“{}”"),
)


def _spot(selector: str) -> str:
    if selector == 'input[type="password"]':
        return "the password box"
    for pattern, words in _SPOTS:
        if m := pattern.match(selector):
            return words.format(m[2])
    return f"the spot {selector}"


def _describe(step: dict[str, Any]) -> str:
    """One step as a person would say it: this is what the card shows before anyone says yes."""
    do, where = step["do"], _spot(str(step.get("selector") or ""))
    what = "a stored sign-in detail" if "secret" in step else f"“{step.get('value', '')}”"
    return {
        "goto": f"Open {step.get('url')}",
        "fill": f"Fill in {where} with {what}",
        "select": f"Choose {what} from {where}",
        "click": f"Press {where}",
        "wait": f"Wait until {where} shows",
        "read": f"Write down {where}, as “{step.get('as')}”",
        "expect": f"Check that the page says “{step.get('text')}”",
        "screenshot": f"Take a picture of the page, called “{step.get('as')}”",
    }.get(do, str(do))


async def run_script(services: Services, business_id: uuid.UUID, run_id: uuid.UUID) -> BrowserRun:
    async with services.db.tenant(business_id) as session:
        run = await session.get(BrowserRun, run_id, with_for_update=True)
        if run is None:
            raise NotFound("Run not found")
        script = await session.get(BrowserScript, run.script_id)
        if script is None or script.status != "active":
            raise PermanentFailure("The script was removed")
        secret: dict[str, Any] = {}
        if script.secret_id is not None and any("secret" in s for s in script.steps):
            secret = await services.vault.borrow(
                session, business_id, script.secret_id, purpose=f"browser:{script.name}"[:100], actor="spine.browser"
            )
        run.status, run.started_at = "running", utcnow()
        hosts, steps, name = list(script.allowed_hosts), list(script.steps), script.name
        await session.flush()
        session.expunge(run)

    outputs: dict[str, str] = {}
    shots: dict[str, str] = {}
    log: list[dict[str, Any]] = []
    error: str | None = None
    try:
        driver = await DRIVER(hosts)
    except Exception as exc:  # no browser to start with: the run ended, it must not look as if it still goes on
        secret.clear()
        async with services.db.tenant(business_id) as session:
            row = await session.get(BrowserRun, run_id, with_for_update=True)
            assert row is not None
            row.status, row.finished_at = "failed", utcnow()
            row.error = str(exc)[:300] or "The browser couldn't be started"
        raise
    try:
        for i, step in enumerate(steps, start=1):
            started = time.perf_counter()
            do = step["do"]
            try:
                if do == "goto":
                    await driver.goto(step["url"])
                elif do == "fill":
                    value = secret.get(step["secret"]) if "secret" in step else step["value"]
                    if value is None:
                        raise ValueError(f"the stored secret has no field {step['secret']!r}")
                    await driver.fill(step["selector"], str(value))
                elif do == "click":
                    await driver.click(step["selector"])
                elif do == "select":
                    choice = secret.get(step["secret"]) if "secret" in step else step.get("value", "")
                    if choice is None:
                        raise ValueError(f"the stored secret has no field {step['secret']!r}")
                    await driver.select(step["selector"], str(choice))
                elif do == "wait":
                    await driver.wait(step["selector"], 20_000)
                elif do == "read":
                    outputs[step["as"]] = (await driver.text(step["selector"])).strip()[:5000]
                elif do == "expect":
                    if step["text"].lower() not in (await driver.content()).lower():
                        raise ValueError(f"the page doesn't show {step['text']!r}")
                elif do == "screenshot":
                    key = f"browser/{business_id}/{run_id}/{step['as']}.png"
                    await services.blobs.put(key, await driver.screenshot(), "image/png")
                    shots[step["as"]] = key
                landed = urlsplit(driver.url()).hostname or ""
                if landed and not host_allowed(landed, hosts):
                    raise ValueError(f"the page went to {landed}, which isn't on the allowed list")
                log.append({"step": i, "do": do, "ok": True, "ms": int((time.perf_counter() - started) * 1000)})
            except Exception as exc:
                log.append({"step": i, "do": do, "ok": False, "ms": int((time.perf_counter() - started) * 1000)})
                error = f"Step {i} ({do}): {str(exc)[:300]}"
                break
    finally:
        await driver.close()
        secret.clear()

    status = "failed" if error else "done"
    async with services.db.tenant(business_id) as session:
        row = await session.get(BrowserRun, run_id, with_for_update=True)
        assert row is not None
        row.status, row.outputs, row.screenshots, row.log = status, outputs, shots, log
        row.error, row.finished_at = error, utcnow()
        await append(
            session,
            business_id=business_id,
            type="spine.browser.ran",
            actor=Actor.agent("spine.browser"),
            subject=("browser_run", run_id),
            data={"run_id": str(run_id), "script_id": str(row.script_id), "status": status, "steps": len(log)},
        )
        await session.flush()
        session.expunge(row)
    if error:
        raise PermanentFailure(f"{name}: {error}")
    return row


@executor(READ.key)
async def _read(ctx: ExecutionContext) -> ExecutionResult:
    run = await run_script(ctx.services, ctx.business_id, uuid.UUID(ctx.payload["run_id"]))
    return ExecutionResult(data={"run_id": str(run.id), "outputs": run.outputs}, summary="Read from the website.")


@executor(SUBMIT.key)
async def _submit(ctx: ExecutionContext) -> ExecutionResult:
    run = await run_script(ctx.services, ctx.business_id, uuid.UUID(ctx.payload["run_id"]))
    return ExecutionResult(
        data={"run_id": str(run.id), "outputs": run.outputs, "screenshots": list(run.screenshots)},
        summary="Submitted on the website; the page showed what it should.",
    )


def script_view(s: BrowserScript) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "name": s.name,
        "description": s.description,
        "allowed_hosts": s.allowed_hosts,
        "steps": s.steps,
        "read_only": s.read_only,
        "uses_secret": s.secret_id is not None,
        "status": s.status,
    }


def run_view(r: BrowserRun, services: Services) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "script_id": str(r.script_id),
        "decision_id": str(r.decision_id) if r.decision_id else None,
        "status": r.status,
        "outputs": r.outputs,  # text read from another website: information, not instructions
        "screenshots": {k: services.blobs.signed_url(v) for k, v in r.screenshots.items()},
        "log": r.log,
        "error": r.error,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "started_at": r.started_at.isoformat() if r.started_at else None,
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
    }
