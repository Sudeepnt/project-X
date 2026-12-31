"""The FastAPI application."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import Scope

from projectx import __version__
from projectx.api.errors import install_error_handlers, problem
from projectx.api.middleware import RequestContextMiddleware
from projectx.logconfig import configure_logging
from projectx.modules.network.a2a_api import public_router as a2a_public_router
from projectx.modules.network.a2a_api import router as a2a_router
from projectx.modules.network.a2a_api import verify_router as mandates_verify_router
from projectx.services import Services
from projectx.settings import Settings, get_settings
from projectx.spine.activation.api import router as activation_router
from projectx.spine.api import public_router as spine_public_router
from projectx.spine.api import router as spine_router
from projectx.spine.apps.api import public_router as apps_public_router
from projectx.spine.apps.api import router as apps_router
from projectx.spine.assistant.api import router as assistant_router
from projectx.spine.bench.api import bench_router
from projectx.spine.bench.api import router as help_router
from projectx.spine.billing.api import public_router as billing_public_router
from projectx.spine.billing.api import router as billing_router
from projectx.spine.billing.pricing_test_api import router as price_prices_router
from projectx.spine.billing.pricing_test_api import staff_router as price_tests_router
from projectx.spine.brain.api import router as brain_router
from projectx.spine.browser.api import router as browser_router
from projectx.spine.calendar.api import public_router as calendar_public_router
from projectx.spine.calendar.api import router as calendar_router
from projectx.spine.context.api import router as context_router
from projectx.spine.coordinator_api import router as coordinator_router
from projectx.spine.dashboard_api import public_router as dashboard_public_router
from projectx.spine.dashboard_api import router as dashboard_router
from projectx.spine.desk.api import pro_router as desk_pro_router
from projectx.spine.desk.api import router as desk_router
from projectx.spine.executives_api import router as executives_router
from projectx.spine.floor.api import router as floor_router
from projectx.spine.floor.desk import router as floor_desk_router
from projectx.spine.founder_channels_api import router as founder_channels_router
from projectx.spine.founder_channels_api import webhooks as founder_webhooks
from projectx.spine.gateway.own_models_api import business_router as learning_router
from projectx.spine.gateway.own_models_api import router as own_models_router
from projectx.spine.history_import_api import router as history_import_router
from projectx.spine.identity.api import router as identity_router
from projectx.spine.incidents_api import router as incidents_router
from projectx.spine.integrations.api import router as integrations_router
from projectx.spine.mailbox.api import public_router as mailbox_public_router
from projectx.spine.mailbox.api import router as mailbox_router
from projectx.spine.mailbox.bounce_webhooks import public_router as bounce_public_router
from projectx.spine.map.api import desk_router as map_desk_router
from projectx.spine.map.api import router as map_router
from projectx.spine.marketplace.api import business_router as marketplace_business_router
from projectx.spine.marketplace.api import router as marketplace_router
from projectx.spine.modules import load_modules
from projectx.spine.ontology.api import keys_router as sdk_keys_router
from projectx.spine.ontology.api import router as sdk_router
from projectx.spine.open_questions_api import router as open_questions_router
from projectx.spine.packs.api import router as packs_router
from projectx.spine.playbooks_api import router as playbooks_router
from projectx.spine.region_api import router as region_router
from projectx.spine.sops_api import router as sops_router
from projectx.spine.stages_api import router as stages_router
from projectx.spine.support.api import desk_router as support_desk_router
from projectx.spine.support.api import router as ask_us_router
from projectx.spine.tenancy.api import router as tenancy_router
from projectx.spine.toolbox.api import desk_router as toolbox_desk_router
from projectx.spine.toolbox.api import router as toolbox_router
from projectx.spine.tracing_api import router as tracing_router
from projectx.spine.twin.api import router as twin_router

_RESERVED_PREFIXES = ("api/", "l/", "p/", "u/", "files/", "webhooks/", "healthz", "readyz", "public/", "a2a/")


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)
    loaded = load_modules()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        svc = services or Services.create(settings)
        app.state.services = svc
        try:
            yield
        finally:
            if services is None:
                await svc.close()

    app = FastAPI(
        title=f"{settings.app_name} API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    install_error_handlers(app)
    from urllib.parse import urlparse

    from projectx.modules.product.website_api import CustomDomainMiddleware

    app.add_middleware(CustomDomainMiddleware, platform_host=urlparse(settings.base_url).hostname or "localhost")
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(RequestContextMiddleware, settings=settings)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    async def readyz(request: Request) -> Response:
        try:
            async with request.app.state.services.db.session() as session:
                await session.execute(text("SELECT 1"))
        except Exception:
            return problem(503, "not_ready", "Database unavailable")
        return JSONResponse({"status": "ready"})

    @app.get("/healthz/deep", include_in_schema=False)
    async def healthz_deep(request: Request) -> Response:
        """For an outside monitor: is work being done, not only is the server up. Says yes or no, nothing else."""
        from projectx.spine.platform_health import alive

        try:
            ok = await alive(request.app.state.services)
        except Exception:
            ok = False
        return JSONResponse({"status": "ok" if ok else "bad"}, status_code=200 if ok else 503)

    @app.get("/files/{key:path}", include_in_schema=False)
    async def files(key: str, e: int, s: str, request: Request) -> Response:
        blobs = request.app.state.services.blobs
        if not blobs.verify(key, e, s):
            return problem(403, "forbidden", "This file link is invalid or has expired")
        data, content_type = await blobs.get(key)
        return Response(data, media_type=content_type, headers={"Cache-Control": "private, max-age=3600"})

    app.include_router(identity_router)
    app.include_router(tenancy_router)
    app.include_router(spine_router)
    app.include_router(spine_public_router)
    app.include_router(billing_router)
    app.include_router(billing_public_router)
    app.include_router(calendar_router)
    app.include_router(calendar_public_router)
    app.include_router(mailbox_router)
    app.include_router(mailbox_public_router)
    app.include_router(bounce_public_router)
    app.include_router(assistant_router)
    app.include_router(context_router)
    app.include_router(integrations_router)
    app.include_router(apps_router)
    app.include_router(apps_public_router)
    app.include_router(brain_router)
    app.include_router(desk_router)
    app.include_router(desk_pro_router)
    app.include_router(help_router)
    app.include_router(bench_router)
    app.include_router(ask_us_router)
    app.include_router(support_desk_router)
    app.include_router(map_router)
    app.include_router(map_desk_router)
    app.include_router(toolbox_router)
    app.include_router(toolbox_desk_router)
    app.include_router(packs_router)
    app.include_router(activation_router)
    app.include_router(tracing_router)
    app.include_router(browser_router)
    app.include_router(dashboard_router)
    app.include_router(dashboard_public_router)
    app.include_router(incidents_router)
    app.include_router(stages_router)
    app.include_router(a2a_public_router)
    app.include_router(a2a_router)
    app.include_router(mandates_verify_router)
    app.include_router(own_models_router)
    app.include_router(learning_router)
    app.include_router(marketplace_router)
    app.include_router(region_router)
    app.include_router(open_questions_router)
    app.include_router(executives_router)
    app.include_router(floor_router)
    app.include_router(floor_desk_router)
    app.include_router(twin_router)
    app.include_router(sdk_keys_router)
    app.include_router(sdk_router)
    app.include_router(founder_channels_router)
    app.include_router(founder_webhooks)
    app.include_router(coordinator_router)
    app.include_router(playbooks_router)
    app.include_router(sops_router)
    app.include_router(history_import_router)
    app.include_router(price_prices_router)
    app.include_router(price_tests_router)
    app.include_router(marketplace_business_router)
    for module in loaded:
        for router in module.routers:
            app.include_router(router)
        for router in module.public_routers:
            app.include_router(router)

    _mount_web(app)
    return app


class ImmutableStaticFiles(StaticFiles):
    """Build assets have content hashes in their names, so browsers may cache them forever."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def _mount_web(app: FastAPI) -> None:
    """Serve the built cockpit (web/dist) from the same origin, with client-side routing."""
    dist = Path(__file__).resolve().parents[4] / "web" / "dist"
    index = dist / "index.html"
    if not index.exists():
        return
    if (dist / "assets").exists():
        app.mount("/assets", ImmutableStaticFiles(directory=dist / "assets"), name="assets")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def spa(path: str) -> Response:
        if path.startswith(_RESERVED_PREFIXES):
            return problem(404, "not_found", "Not found")
        candidate = (dist / path).resolve()
        if path and dist in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
