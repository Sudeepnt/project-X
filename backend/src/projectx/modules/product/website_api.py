"""Website endpoints: build (three ways), edit, publish, connect domains; and the public site itself."""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.modules.product import website as web
from projectx.modules.product.models import Site, SiteDomain
from projectx.services import Services
from projectx.spine import ways
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/product/sites", tags=["product: website"])
public_router = APIRouter(tags=["public: websites"])
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[2] / "templates"))


async def _view(ctx: BusinessDep, site: Site) -> dict[str, Any]:
    domains = list((await ctx.session.execute(select(SiteDomain).where(SiteDomain.site_id == site.id))).scalars())
    s = ctx.services.settings
    return web.site_view(site, ctx.business, s.base_url, domains, s.sites_cname_target)


class CreateIn(BaseModel):
    theme: str = "clean"


@router.post("", status_code=201)
async def create_site(body: CreateIn, ctx: EditorDep) -> dict[str, Any]:
    """The free way: a full site from your brand, in a theme. Costs nothing."""
    return await _view(ctx, await web.create(ctx.session, ctx.business, theme=body.theme, user_id=ctx.user.id))


@router.get("")
async def list_sites(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(Site).order_by(Site.created_at))).scalars()
    return {
        "items": [await _view(ctx, s) for s in rows],
        "ways": ways.job_view(ways.JOBS["website"], ways.style_of(ctx.business)),
    }


@router.get("/{site_id}")
async def get_site(site_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    return await _view(ctx, await web.get(ctx.session, site_id))


class EditIn(BaseModel):
    pages: list[dict[str, Any]] | None = None
    theme: str | None = None
    name: str | None = Field(default=None, max_length=200)
    logo_svg: str | None = Field(default=None, max_length=60_000)


@router.patch("/{site_id}")
async def edit_site(site_id: uuid.UUID, body: EditIn, ctx: EditorDep) -> dict[str, Any]:
    site = await web.get(ctx.session, site_id, lock=True)
    await web.edit(
        ctx.session,
        site,
        pages=body.pages,
        theme=body.theme,
        name=body.name,
        logo_svg=body.logo_svg,
        user_id=ctx.user.id,
    )
    return await _view(ctx, site)


class AdvancedIn(BaseModel):
    brief: str = Field(min_length=10, max_length=4000)
    confirm_cost_usd: float | None = Field(default=None, description="Confirm the top of the estimate to start")


@router.post("/{site_id}/advanced")
async def build_advanced(site_id: uuid.UUID, body: AdvancedIn, ctx: OwnerDep) -> dict[str, Any]:
    """The advanced way: the strongest model writes custom pages and styling. Starts only once you confirm the
    cost; the result is a draft you can still edit before publishing."""
    ways.require_confirmed("advanced", body.confirm_cost_usd, web.ADVANCED_ESTIMATE)
    await web.get(ctx.session, site_id)
    site = await web.build_advanced(ctx.services, ctx.business_id, site_id, body.brief, ctx.user.id)
    return await _view(ctx, await web.get(ctx.session, site.id))


class AgencyIn(BaseModel):
    brief: str = Field(min_length=10, max_length=4000)
    budget: str = Field(default="", max_length=100)
    deadline: str = Field(default="", max_length=100)


@router.post("/{site_id}/agency")
async def ask_agency(site_id: uuid.UUID, body: AgencyIn, ctx: OwnerDep) -> dict[str, Any]:
    """The human way: a web professional quotes and builds it through the desk. Nothing is paid until you accept."""
    site = await web.get(ctx.session, site_id, lock=True)
    request_id = await web.ask_agency(
        ctx.session,
        ctx.business,
        site,
        brief=body.brief,
        budget=body.budget,
        deadline=body.deadline,
        user_id=ctx.user.id,
    )
    return {"desk_request_id": str(request_id), "site": await _view(ctx, site)}


@router.post("/{site_id}/publish")
async def publish(site_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    """Going live is public, so it becomes a decision card (approve it, and it can be undone)."""
    site = await web.get(ctx.session, site_id)
    outcome = await web.propose_publish(ctx.session, ctx.business, site)
    return {"status": outcome.status, "decision_id": str(outcome.decision_id) if outcome.decision_id else None}


class DomainIn(BaseModel):
    hostname: str = Field(min_length=4, max_length=253)


@router.post("/{site_id}/domains", status_code=201)
async def add_domain(site_id: uuid.UUID, body: DomainIn, ctx: OwnerDep) -> dict[str, Any]:
    """Connect a domain you own: add the two DNS records shown, then verify."""
    site = await web.get(ctx.session, site_id)
    domain = await web.add_domain(ctx.session, ctx.business, site, body.hostname)
    return web.domain_view(domain, ctx.services.settings.sites_cname_target)


@router.post("/{site_id}/domains/{domain_id}/verify")
async def verify_domain(site_id: uuid.UUID, domain_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    domain = await web.verify_domain(ctx.services, ctx.business_id, domain_id)
    if domain.site_id != site_id:
        raise NotFound("Domain not found")
    return web.domain_view(domain, ctx.services.settings.sites_cname_target)


@router.delete("/{site_id}/domains/{domain_id}", status_code=204)
async def remove_domain(site_id: uuid.UUID, domain_id: uuid.UUID, ctx: OwnerDep) -> None:
    from projectx.spine.routing.models import RoutingKey

    domain = await ctx.session.get(SiteDomain, domain_id)
    if domain is None or domain.site_id != site_id:
        raise NotFound("Domain not found")
    web.DOMAIN_CACHE.pop(domain.hostname, None)
    key = await ctx.session.get(RoutingKey, ("domain", domain.hostname))
    if key is not None:
        await ctx.session.delete(key)
    await ctx.session.delete(domain)


# ---------------------------------------------------------------- the public site


def _services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


async def _live(services: Services, business_slug: str, preview: bool) -> tuple[Business, Site, dict[str, Any]]:
    async with services.db.session() as session:
        business = await session.scalar(select(Business).where(Business.slug == business_slug))
    if business is None:
        raise NotFound("Site not found")
    async with services.db.tenant(business.id) as session:
        site = await session.scalar(select(Site).order_by(Site.published_at.desc().nulls_last(), Site.created_at))
        if site is None:
            raise NotFound("Site not found")
        session.expunge(site)
    if preview:
        return (
            business,
            site,
            {
                "pages": site.pages,
                "css": site.custom_css,
                "theme": site.theme,
                "name": site.name,
                "settings": site.settings,
            },
        )
    if not site.published:
        raise NotFound("Site not found")
    return business, site, site.published


async def _render(request: Request, business_slug: str, page_slug: str, *, sent: bool = False) -> Response:
    from projectx.modules.gtm.growth.public import _form_token

    services = _services(request)
    preview = request.query_params.get("preview") == "1"
    business, site, live = await _live(services, business_slug, preview)
    page = next((p for p in live["pages"] if p["slug"] == (page_slug or "home")), None)
    if page is None:
        raise NotFound("Page not found")
    on_domain = request.scope.get("site_host") is not None
    base = "" if on_domain else f"/s/{business.slug}"
    ts = int(time.time())
    context = web.render_context(
        business, live["name"], live["settings"], live["theme"], live["pages"], page, live["css"], base
    )
    context |= {
        "sent": sent,
        "form_ts": ts,
        "form_token": _form_token(services.settings.secret_key.get_secret_value(), site.id, ts),
    }
    response = templates.TemplateResponse(request, "sites/site.html", context)
    if preview:
        response.headers["X-Robots-Tag"] = "noindex"
    response.headers["Cache-Control"] = "no-store" if preview else "public, max-age=60"
    return response


@public_router.get("/s/{business_slug}", include_in_schema=False)
async def site_home(business_slug: str, request: Request) -> Response:
    return await _render(request, business_slug, "home")


@public_router.get("/s/{business_slug}/{page_slug}", include_in_schema=False)
async def site_page(business_slug: str, page_slug: str, request: Request) -> Response:
    return await _render(request, business_slug, page_slug)


@public_router.post("/s/{business_slug}/contact", include_in_schema=False)
async def site_contact(business_slug: str, request: Request) -> Response:
    """The contact form: the visitor becomes a lead, and the message lands in the inbox to answer."""
    from projectx.modules.gtm.crm.lifecycle import Cause, upsert_contact
    from projectx.modules.gtm.growth.public import _form_token
    from projectx.spine.ledger.service import Actor

    services = _services(request)
    form = await request.form()
    business, site, _ = await _live(services, business_slug, False)
    ts = str(form.get("ts") or "0")
    expected = _form_token(services.settings.secret_key.get_secret_value(), site.id, int(ts) if ts.isdigit() else 0)
    fresh = ts.isdigit() and 2 <= time.time() - int(ts) <= 86_400  # bots post instantly; stale forms expire
    if form.get("website") or form.get("tk") != expected or not fresh:
        return await _render(request, business_slug, "contact", sent=True)  # say thanks; keep nothing
    email = str(form.get("email") or "").strip()[:200]
    if "@" not in email:
        raise ValidationFailed("Please give an email address")
    async with services.db.tenant(business.id) as session:
        loaded = await session.get(Business, business.id)
        assert loaded is not None
        contact, _ = await upsert_contact(
            session,
            loaded,
            source="website",
            cause=Cause("website_form", site.id, Actor.public()),
            email=email,
            name=str(form.get("name") or "")[:120] or None,
            attributes={"website_message": str(form.get("message") or "")[:4000]},
        )
        from projectx.spine.notifications.service import notify

        who = str(form.get("name") or "") or "Someone"
        await notify(
            session,
            business.id,
            kind="website.message",
            title=f"{who[:80]} wrote through your website",
            body=str(form.get("message") or "")[:300],
            link=f"/gtm/contacts/{contact.id}",
        )
    return await _render(request, business_slug, "contact", sent=True)


@public_router.get("/api/v1/public/sites/tls-allowed", include_in_schema=False)
async def tls_allowed(domain: str, request: Request) -> Response:
    """For the web server's on-demand HTTPS: issue a certificate only for verified customer domains."""
    from projectx.spine.routing.models import RoutingKey

    services = _services(request)
    host = domain.strip().lower().rstrip(".")
    async with services.db.session() as session:
        key = await session.get(RoutingKey, ("domain", host))
    if key is None:
        return Response(status_code=404)
    async with services.db.tenant(key.business_id) as session:
        d = await session.get(SiteDomain, key.target_id) if key.target_id else None
    return Response(status_code=200 if d is not None and d.status == "verified" else 404)


class CustomDomainMiddleware:
    """Requests that arrive on a customer's verified domain are served their website; everything else passes."""

    PASS = ("/api/", "/oauth/", "/assets/", "/webhooks/", "/s/")
    TTL = 60.0

    def __init__(self, app: Any, platform_host: str) -> None:
        self.app = app
        self.platform_host = platform_host
        self.cache = web.DOMAIN_CACHE

    async def _slug_for(self, services: Services, host: str) -> str | None:
        hit = self.cache.get(host)
        if hit and time.monotonic() - hit[1] < self.TTL:
            return hit[0]
        from projectx.spine.routing.models import RoutingKey

        slug = None
        async with services.db.session() as session:
            key = await session.get(RoutingKey, ("domain", host))
            business = await session.get(Business, key.business_id) if key else None
        if key is not None and business is not None and key.target_id:
            async with services.db.tenant(business.id) as session:
                d = await session.get(SiteDomain, key.target_id)
            slug = business.slug if d is not None and d.status == "verified" else None
        self.cache[host] = (slug, time.monotonic())
        return slug

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http" and not str(scope.get("path", "")).startswith(self.PASS):
            host = next((v.decode().split(":")[0].lower() for k, v in scope.get("headers", []) if k == b"host"), "")
            app = scope.get("app")
            services = getattr(getattr(app, "state", None), "services", None)
            if host and host != self.platform_host and services is not None:
                slug = await self._slug_for(services, host)
                if slug:
                    path = scope["path"]
                    scope = {
                        **scope,
                        "path": f"/s/{slug}" + ("" if path == "/" else path),
                        "site_host": host,
                        "raw_path": None,
                    }
        await self.app(scope, receive, send)
