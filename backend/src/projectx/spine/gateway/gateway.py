"""The model gateway: one door to every model (blueprint §8, Figure 4).

For each request it (1) checks the business's daily compute cap, (2) serves an identical earlier
answer from cache, (3) starts on the lowest configured rung, validates the answer against the
output schema and the request's verifier, and climbs one rung only when that check fails, and
(4) logs every attempt with tokens and cost in its own transaction, so the spending report is
complete even when the caller's work rolls back.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import orjson
import structlog
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from projectx.db.database import Database
from projectx.kernel.tasks import current_task
from projectx.kernel.time import utcnow
from projectx.settings import Settings
from projectx.spine import practice
from projectx.spine import region as region_rules
from projectx.spine.gateway.contracts import (
    RUNG_ORDER,
    ChatMessage,
    ComputeCapReached,
    ModelRequest,
    ModelResult,
    ModelsExhausted,
    ModelsRateLimited,
    ProviderError,
    ProviderRateLimited,
    ProviderResponse,
    Rung,
    SecondLookVerdict,
    TaskLimitReached,
)
from projectx.spine.gateway.models import ModelCache, ModelCall
from projectx.spine.gateway.pricing import cost_micro_usd, price_for, worst_case_micro_usd
from projectx.spine.gateway.providers import BUILDERS, Provider
from projectx.spine.gateway.schema import strict_json_schema

log = structlog.get_logger("gateway")

CapResolver = Callable[[uuid.UUID], Awaitable[int]]


def parse_rung(spec: str) -> tuple[str, str]:
    provider, _, model = spec.partition(":")
    if not provider or not model:
        raise ValueError(f"model rung must look like 'provider:model', got {spec!r}")
    return provider, model


@dataclass
class Route:
    """Which models one business uses: the platform's, or its own server and keys."""

    rungs: dict[Rung, tuple[str, str]]
    hard: tuple[str, str]
    providers: dict[str, Provider]


RouteResolver = Callable[[uuid.UUID], Awaitable["Route | None"]]
ROUTE_TTL_S = 60.0


class ModelGateway:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        *,
        cap_resolver: CapResolver | None = None,
        providers: dict[str, Provider] | None = None,
    ) -> None:
        self._settings = settings
        self._db = db
        self._rungs: dict[Rung, tuple[str, str]] = {
            "small": parse_rung(settings.llm_small),
            "mid": parse_rung(settings.llm_mid),
            "frontier": parse_rung(settings.llm_frontier),
        }
        self._hard = parse_rung(settings.llm_hard)
        self._providers: dict[str, Provider] = providers if providers is not None else self._build_providers(settings)
        self._check_prices()
        self._cap_resolver = cap_resolver
        self._route_resolver: RouteResolver | None = None
        self._routes: dict[uuid.UUID, tuple[float, Route | None]] = {}
        self._cache_ttl = timedelta(hours=settings.llm_cache_ttl_hours)
        self._own: tuple[float, dict[str, tuple[str, str]]] = (0.0, {})
        self._regions: dict[uuid.UUID, str | None] = {}

    @staticmethod
    def _build_providers(settings: Settings) -> dict[str, Provider]:
        """Every provider this server can use. A new one is a line in BUILDERS (see providers.py), nothing else."""
        built = {name: build(settings) for name, build in BUILDERS.items()}
        return {name: provider for name, provider in built.items() if provider is not None}

    def _check_prices(self) -> None:
        """A model without a known price would count as free, and no spending limit would ever stop it. So outside
        development the server doesn't start until every model it is set to use has a price (0 is a price)."""
        missing = sorted(
            {
                model
                for provider, model in (*self._rungs.values(), self._hard)
                if provider != "offline" and provider in self._providers and price_for(model) is None
            }
        )
        if not missing:
            return
        message = (
            f"No price is known for {', '.join(missing)}. Set PX_LLM_PRICES, e.g. "
            f'{{"{missing[0]}": [input, output, cache_read, cache_write]}} in USD per million tokens.'
        )
        if not self._settings.is_dev:
            raise RuntimeError(message)
        log.warning("gateway.no_price", models=missing)

    def describe(self) -> dict[str, Any]:
        """What each rung points at, for the settings screen. No secrets."""
        out: dict[str, Any] = {
            rung: {
                "provider": provider,
                "model": model,
                "available": provider in self._providers and self._allowed(provider, hard=False),
            }
            for rung, (provider, model) in self._rungs.items()
        }
        provider, model = self._hard
        out["hard"] = {"provider": provider, "model": model, "available": provider in self._providers}
        return out

    def _allowed(self, provider: str, *, hard: bool) -> bool:
        """Claude only for hard jobs: enforced here, whatever the rungs are set to."""
        is_claude = provider == "anthropic" or provider.endswith("_anthropic")
        return hard or not is_claude or not self._settings.llm_claude_for_hard_only

    def provider(self, name: str) -> Provider:
        if name not in self._providers:
            raise ValueError(f"no provider {name!r} on this server")
        return self._providers[name]

    def forget_own_models(self) -> None:
        self._own = (0.0, {})

    async def _own_model(self, task: str) -> tuple[str, str] | None:
        """A live model of our own for this task type, if there is one (refreshed every minute)."""
        if self._own[0] <= time.monotonic():
            from projectx.spine.gateway.own_models import live_map

            async with self._db.session() as session:
                self._own = (time.monotonic() + ROUTE_TTL_S, await live_map(session))
        return self._own[1].get(task)

    async def _with_house_rules(self, business_id: uuid.UUID, req: ModelRequest) -> ModelRequest:
        """The written steps and approved lessons for this kind of work go in front of every model that does it."""
        from projectx.spine.sops import TASK_PACK, house_rules

        if req.task not in TASK_PACK:
            return req
        async with self._db.tenant(business_id) as session:
            rules = await house_rules(session, business_id, req.task)
        return replace(req, system=f"{req.system}\n\n{rules}") if rules else req

    def set_cap_resolver(self, resolver: CapResolver) -> None:
        self._cap_resolver = resolver

    def set_route_resolver(self, resolver: RouteResolver) -> None:
        self._route_resolver = resolver

    def provider_names(self) -> list[str]:
        return sorted(self._providers)

    async def _region(self, business_id: uuid.UUID) -> str | None:
        """The business's data region (fixed at creation, so cached for good). A business whose region is this
        deployment's, or an unknown one, has nothing to filter; None means no business row (tests, platform work)."""
        if business_id in self._regions:
            return self._regions[business_id]
        from projectx.spine import region as region_rules
        from projectx.spine.tenancy.models import Business

        async with self._db.session() as session:
            business = await session.get(Business, business_id)
        found = region_rules.of(business, self._settings) if business is not None else None
        self._regions[business_id] = found
        return found

    def forget_route(self, business_id: uuid.UUID) -> None:
        """Call when a business changes its model keys."""
        self._routes.pop(business_id, None)

    async def _route(self, business_id: uuid.UUID) -> Route | None:
        if self._route_resolver is None:
            return None
        cached = self._routes.get(business_id)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        route = await self._route_resolver(business_id)
        self._routes[business_id] = (time.monotonic() + ROUTE_TTL_S, route)
        return route

    async def spent_today_micro_usd(self, business_id: uuid.UUID) -> int:
        start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        async with self._db.tenant(business_id) as session:
            total = await session.scalar(
                select(func.coalesce(func.sum(ModelCall.cost_micro_usd), 0)).where(
                    ModelCall.business_id == business_id, ModelCall.created_at >= start
                )
            )
        return int(total or 0)

    async def _task_limits(self, business_id: uuid.UUID, task_id: uuid.UUID, name: str) -> None:
        """Stop a task that has used its steps or its money, and ask the founder (once per task)."""
        from projectx.spine.notifications.models import Notification
        from projectx.spine.notifications.service import notify

        async with self._db.tenant(business_id) as session:
            steps, micro = (
                await session.execute(
                    select(func.count(), func.coalesce(func.sum(ModelCall.cost_micro_usd), 0)).where(
                        ModelCall.business_id == business_id,
                        ModelCall.correlation_id == task_id,
                        ModelCall.cached.is_(False),
                    )
                )
            ).one()
            max_steps, max_micro = self._settings.llm_task_max_steps, int(self._settings.llm_task_max_usd * 1_000_000)
            if steps < max_steps and micro < max_micro:
                return
            what = f"{steps} model steps" if steps >= max_steps else f"${micro / 1_000_000:.2f} of AI"
            link = f"/tasks/{task_id}"
            told = select(func.count()).select_from(Notification).where(Notification.link == link)
            if await session.scalar(told) == 0:
                await notify(
                    session,
                    business_id,
                    kind="task.limit_reached",
                    level="warning",
                    title=f"A task stopped to ask you: {name}",
                    body=f"It used {what}, its limit. It stopped rather than keep going. Look at what it "
                    "did, then run it again or raise the limit.",
                    link=link,
                )
        raise TaskLimitReached(f"task {task_id} reached its limit ({what})")

    async def _daily_cap(self, business_id: uuid.UUID) -> int:
        if self._cap_resolver is not None:
            return await self._cap_resolver(business_id)
        return int(self._settings.llm_default_daily_cap_usd * 1_000_000)

    def _request_hash(self, req: ModelRequest, chain: list[tuple[Rung, str, str]]) -> str:
        material = orjson.dumps(
            {
                "task": req.task,
                "system": req.system,
                "messages": [[m.role, m.content] for m in req.messages],
                "schema": strict_json_schema(req.output_schema) if req.output_schema else None,
                "effort": req.effort,
                "max_tokens": req.max_tokens,
                "second_look": req.second_look,
                "chain": [[r, p, m] for r, p, m in chain],
            },
            option=orjson.OPT_SORT_KEYS,
        )
        return hashlib.sha256(material).hexdigest()

    async def first_rung(self, business_id: uuid.UUID, req: ModelRequest) -> tuple[Rung, str, str, Provider]:
        """Where a request would go first: (rung, provider name, model, provider). Used by the overnight batch queue."""
        route = await self._route(business_id)
        rung, name, model = self._chain(req, route, await self._region(business_id))[0]
        provider = (route.providers.get(name) if route else None) or self._providers[name]
        return rung, name, model, provider

    async def log_batch(
        self,
        business_id: uuid.UUID,
        req: ModelRequest,
        *,
        rung: Rung,
        provider: str,
        model: str,
        resp: ProviderResponse | None,
        error: str | None = None,
    ) -> uuid.UUID:
        """Log a call that ran inside a provider batch, at the batch price (half the usual rate)."""
        cost = 0
        usage = None
        if resp is not None:
            cost = (
                cost_micro_usd(
                    resp.model if resp.model.startswith("claude") else model,
                    input_tokens=resp.input_tokens,
                    output_tokens=resp.output_tokens,
                    cache_read_tokens=resp.cache_read_tokens,
                    cache_write_tokens=resp.cache_write_tokens,
                )
                // 2
            )
            usage = {
                "input_tokens": resp.input_tokens,
                "output_tokens": resp.output_tokens,
                "cache_read_tokens": resp.cache_read_tokens,
                "cache_write_tokens": resp.cache_write_tokens,
            }
        return await self._log(
            business_id,
            req,
            rung=rung,
            provider=f"{provider}:batch",
            model=resp.model if resp else model,
            status="ok" if resp is not None else "error",
            request_hash=self._request_hash(req, [(rung, provider, model)]),
            cost=cost,
            usage=usage,
            response={"text": resp.text} if resp else None,
            error=error,
        )

    def _chain(
        self, req: ModelRequest, route: Route | None = None, region: str | None = None
    ) -> list[tuple[Rung, str, str]]:
        start, stop = RUNG_ORDER.index(req.rung), RUNG_ORDER.index(req.max_rung)
        rungs = route.rungs if route else self._rungs
        hard = route.hard if route else self._hard
        providers = {**self._providers, **(route.providers if route else {})}
        chain: list[tuple[Rung, str, str]] = []
        seen: set[tuple[str, str]] = set()
        providers = {p: v for p, v in providers.items() if region_rules.provider_allowed(self._settings, p, region)}
        if req.hard and hard[0] in providers:
            # A hard job starts on the hard model; open models stay behind it as the fallback.
            chain.append(("frontier", *hard))
            seen.add(hard)
        for rung in RUNG_ORDER[start : stop + 1]:
            provider, model = rungs[rung]
            if provider in providers and self._allowed(provider, hard=req.hard) and (provider, model) not in seen:
                chain.append((rung, provider, model))
                seen.add((provider, model))
        if not chain:
            chain.append((req.rung, "offline", "draft-fallback"))
        return chain

    async def run(
        self, business_id: uuid.UUID, req: ModelRequest, *, correlation_id: uuid.UUID | None = None
    ) -> ModelResult:
        correlation_id = correlation_id or current_task.get()
        req = await self._with_house_rules(business_id, req)
        route = await self._route(business_id)
        region = await self._region(business_id)
        chain = self._chain(req, route, region)
        if route is None and not req.hard and req.rung == RUNG_ORDER[0]:
            own = await self._own_model(req.task)
            if own is not None and own[0] in self._providers and self._allowed(own[0], hard=False):
                chain.insert(0, ("own", *own))  # its verifier still checks; a failed check climbs as before
        request_hash = self._request_hash(req, chain)

        if req.cache:
            cached = await self._cache_get(business_id, request_hash)
            if cached is not None:
                parsed = (
                    req.output_schema.model_validate(cached["parsed"])
                    if req.output_schema and cached.get("parsed") is not None
                    else None
                )
                call_id = await self._log(
                    business_id,
                    req,
                    rung=chain[0][0],
                    provider="cache",
                    model=cached["model"],
                    status="cached",
                    request_hash=request_hash,
                    cached=True,
                    response={"text": cached["text"]},
                    correlation_id=correlation_id,
                )
                return ModelResult(cached["text"], parsed, "cache", cached["model"], chain[0][0], 0, True, 0, [call_id])

        if correlation_id is not None:
            await self._task_limits(business_id, correlation_id, req.task)
        cap = await self._daily_cap(business_id)
        spent = await self.spent_today_micro_usd(business_id)
        prompt_chars = len(req.system) + sum(len(m.content) for m in req.messages)
        worst = worst_case_micro_usd(chain[0][2], prompt_chars=prompt_chars, max_tokens=req.max_tokens)
        if spent + worst > cap:
            raise ComputeCapReached(spent, cap)

        call_ids: list[uuid.UUID] = []
        rate_limited_for: float | None = None
        problems: list[str] = []
        for attempt, (rung, provider_name, model) in enumerate(chain, start=1):
            provider = (route.providers.get(provider_name) if route else None) or self._providers[provider_name]
            started = time.perf_counter()
            try:
                if await practice.is_down(self._db, business_id, "model host"):  # practice companies only
                    raise ProviderError("practice: the model host is down")
                resp = await provider.complete(model=model, req=req)
            except ProviderRateLimited as exc:
                rate_limited_for = max(rate_limited_for or 0.0, exc.retry_after)
                call_ids.append(
                    await self._log(
                        business_id,
                        req,
                        rung=rung,
                        provider=provider_name,
                        model=model,
                        status=exc.status,
                        request_hash=request_hash,
                        error=str(exc),
                        latency_ms=_ms(started),
                        correlation_id=correlation_id,
                    )
                )
                continue
            except ProviderError as exc:
                problems.append(f"{rung}:{exc}")
                call_ids.append(
                    await self._log(
                        business_id,
                        req,
                        rung=rung,
                        provider=provider_name,
                        model=model,
                        status=exc.status,
                        request_hash=request_hash,
                        error=str(exc),
                        latency_ms=_ms(started),
                        correlation_id=correlation_id,
                    )
                )
                continue

            cost = cost_micro_usd(
                resp.model if resp.model.startswith("claude") else model,
                input_tokens=resp.input_tokens,
                output_tokens=resp.output_tokens,
                cache_read_tokens=resp.cache_read_tokens,
                cache_write_tokens=resp.cache_write_tokens,
            )
            usage = {
                "input_tokens": resp.input_tokens,
                "output_tokens": resp.output_tokens,
                "cache_read_tokens": resp.cache_read_tokens,
                "cache_write_tokens": resp.cache_write_tokens,
            }
            parsed = None
            status, error = "ok", None
            if req.output_schema is not None:
                try:
                    parsed = req.output_schema.model_validate_json(resp.text)
                except ValidationError as exc:
                    status, error = "invalid", f"schema validation failed: {exc.error_count()} errors"
            result = ModelResult(resp.text, parsed, provider_name, resp.model, rung, cost, False, attempt, call_ids)
            if status == "ok" and req.verifier is not None:
                problem = req.verifier(result)
                if problem:
                    status, error = "verifier_failed", problem
            if status == "ok" and req.second_look:
                result.second_look = await self._second_look(
                    business_id,
                    req,
                    route,
                    result,
                    provider_name,
                    model_used=resp.model,
                    correlation_id=correlation_id,
                )
                if result.second_look.get("passed") is False:
                    status, error = "second_look_failed", f"second model: {result.second_look['reason']}"[:500]
            call_id = await self._log(
                business_id,
                req,
                rung=rung,
                provider=provider_name,
                model=resp.model,
                status=status,
                request_hash=request_hash,
                cost=cost,
                usage=usage,
                response={"text": resp.text[:20000]},
                error=error,
                latency_ms=_ms(started),
                correlation_id=correlation_id,
            )
            call_ids.append(call_id)
            if status != "ok":
                problems.append(f"{rung}:{error}")
                continue
            result.call_ids = call_ids
            if req.cache:
                await self._cache_put(business_id, request_hash, result)
            return result

        if rate_limited_for is not None and not problems:
            raise ModelsRateLimited(rate_limited_for)
        raise ModelsExhausted("; ".join(problems) or "no model produced an acceptable answer")

    def _checkers(
        self, route: Route | None, producer_provider: str, producer_model: str, region: str | None = None
    ) -> list[tuple[str, str]]:
        """Models that may mark the work: never the one that wrote it, never the offline stand-in; another provider
        first (the least alike), then another model on the same one."""
        providers = {**self._providers, **(route.providers if route else {})}
        rungs = route.rungs if route else self._rungs
        hard = route.hard if route else self._hard
        pairs: list[tuple[str, str]] = []
        for rung in reversed(RUNG_ORDER):  # the strongest available checks first
            pairs.append(rungs[rung])
        pairs.append(hard)
        out: list[tuple[str, str]] = []
        for prov, model in pairs:
            if prov == "offline" or prov not in providers or model == producer_model or (prov, model) in out:
                continue
            if not region_rules.provider_allowed(self._settings, prov, region):
                continue
            if not self._allowed(prov, hard=(prov, model) == hard):
                continue
            out.append((prov, model))
        return sorted(out, key=lambda pm: pm[0] == producer_provider)  # stable: other providers go first

    async def _second_look(
        self,
        business_id: uuid.UUID,
        req: ModelRequest,
        route: Route | None,
        result: ModelResult,
        producer_provider: str,
        *,
        model_used: str,
        correlation_id: uuid.UUID | None,
    ) -> dict[str, Any]:
        """A different model reads the work against the request's rules. No other model, or an unreadable answer,
        is reported as skipped rather than passed: the caller can see the work was not independently checked."""
        providers = {**self._providers, **(route.providers if route else {})}
        for prov, model in self._checkers(route, producer_provider, model_used, await self._region(business_id)):
            check = ModelRequest(
                task=f"{req.task}.second_look",
                system=(
                    "You check another model's work against the rules you are given. Be strict and brief. Answer "
                    'only JSON: {"passed": true or false, "reason": "what is wrong, if anything"}.'
                ),
                messages=[
                    ChatMessage(
                        "user",
                        f"Rules the work must follow:\n{req.second_look}\n\nThe task was:\n"
                        + "\n".join(m.content for m in req.messages)[:6000]
                        + f"\n\nThe work to check:\n{result.text[:8000]}",
                    )
                ],
                output_schema=SecondLookVerdict,
                max_tokens=400,
                effort="low",
                rung="mid",
                cache=False,
                context={"second_look": True, "for_task": req.task},
            )
            started = time.perf_counter()
            try:
                resp = await providers[prov].complete(model=model, req=check)
                verdict = SecondLookVerdict.model_validate_json(resp.text)
            except (ProviderError, ValidationError) as exc:
                await self._log(
                    business_id,
                    check,
                    rung="mid",
                    provider=prov,
                    model=model,
                    status="error",
                    request_hash=self._request_hash(check, [("mid", prov, model)]),
                    error=str(exc)[:300],
                    latency_ms=_ms(started),
                    correlation_id=correlation_id,
                )
                continue
            cost = cost_micro_usd(
                resp.model if resp.model.startswith("claude") else model,
                input_tokens=resp.input_tokens,
                output_tokens=resp.output_tokens,
                cache_read_tokens=resp.cache_read_tokens,
                cache_write_tokens=resp.cache_write_tokens,
            )
            await self._log(
                business_id,
                check,
                rung="mid",
                provider=prov,
                model=resp.model,
                status="ok",
                request_hash=self._request_hash(check, [("mid", prov, model)]),
                cost=cost,
                usage={
                    "input_tokens": resp.input_tokens,
                    "output_tokens": resp.output_tokens,
                    "cache_read_tokens": resp.cache_read_tokens,
                    "cache_write_tokens": resp.cache_write_tokens,
                },
                response={"text": resp.text[:2000]},
                latency_ms=_ms(started),
                correlation_id=correlation_id,
            )
            return {"checked_by": f"{prov}:{resp.model}", "passed": verdict.passed, "reason": verdict.reason[:500]}
        return {"checked_by": None, "skipped": "no other model was available to check this work"}

    async def _log(
        self,
        business_id: uuid.UUID,
        req: ModelRequest,
        *,
        rung: Rung,
        provider: str,
        model: str,
        status: str,
        request_hash: str,
        cost: int = 0,
        usage: dict[str, int] | None = None,
        response: dict[str, Any] | None = None,
        error: str | None = None,
        latency_ms: int = 0,
        cached: bool = False,
        correlation_id: uuid.UUID | None = None,
    ) -> uuid.UUID:
        prompt = None
        if self._settings.llm_log_prompts:
            prompt = {
                "system": req.system[:20000],
                "messages": [[m.role, m.content[:20000]] for m in req.messages],
                "context": req.context,
            }
        call = ModelCall(
            business_id=business_id,
            task=req.task,
            rung=rung,
            provider=provider,
            model=model,
            status=status,
            cost_micro_usd=cost,
            latency_ms=latency_ms,
            cached=cached,
            request_hash=request_hash,
            prompt=prompt,
            response=response,
            error=error,
            correlation_id=correlation_id,
            **(usage or {}),
        )
        try:
            async with self._db.tenant(business_id) as session:
                session.add(call)
        except Exception:  # cost logging must never break the work itself
            log.exception("gateway.log_failed", task=req.task)
        return call.id

    async def _cache_get(self, business_id: uuid.UUID, request_hash: str) -> dict[str, Any] | None:
        async with self._db.tenant(business_id) as session:
            row = await session.scalar(
                select(ModelCache).where(
                    ModelCache.business_id == business_id,
                    ModelCache.request_hash == request_hash,
                    ModelCache.expires_at > func.now(),
                )
            )
            return dict(row.response) if row is not None else None

    async def _cache_put(self, business_id: uuid.UUID, request_hash: str, result: ModelResult) -> None:
        payload = {
            "text": result.text,
            "model": result.model,
            "parsed": result.parsed.model_dump(mode="json") if result.parsed is not None else None,
        }
        try:
            async with self._db.tenant(business_id) as session:
                stmt = insert(ModelCache).values(
                    business_id=business_id,
                    request_hash=request_hash,
                    response=payload,
                    model=result.model,
                    expires_at=utcnow() + self._cache_ttl,
                )
                await session.execute(
                    stmt.on_conflict_do_update(
                        index_elements=[ModelCache.business_id, ModelCache.request_hash],
                        set_={"response": payload, "model": result.model, "expires_at": utcnow() + self._cache_ttl},
                    )
                )
        except Exception:
            log.exception("gateway.cache_put_failed")


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
