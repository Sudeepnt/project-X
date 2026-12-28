"""Website endpoints: build (three ways), edit, publish, connect domains; and the public site itself."""

from __future__ import annotations

import time
import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel import keys
from projectx.kernel.errors import NotFound, RateLimited
from projectx.kernel.time import utcnow
from projectx.modules.product import live
from projectx.modules.product import website as web
from projectx.modules.product.models import Site, SiteDomain
from projectx.modules.product.offers import offer_key
from projectx.services import Services
from projectx.spine import ways
from projectx.spine.look import page_templates
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/product/sites", tags=["product: website"])
public_router = APIRouter(tags=["public: websites"])
templates = page_templates()
templates.env.filters["okey"] = offer_key
MAX_FORM_BYTES = 64_000


async def _view(ctx: BusinessDep, site: Site) -> dict[str, Any]:
    from projectx.spine.decisions.models import Decision

    domains = list((await ctx.session.execute(select(SiteDomain).where(SiteDomain.site_id == site.id))).scalars())
    s = ctx.services.settings
    view = web.site_view(site, ctx.business, s.sites_url, domains, s.sites_cname_target)
    # A publish that waits for a yes, so a screen can say so (and not ask twice).
    waiting = await ctx.session.scalar(
        select(Decision.id)
        .where(
            Decision.subject_id == site.id,
            Decision.action_type == web.PUBLISH,
            Decision.status == "pending",
            Decision.payload["only"].astext.is_(None),
        )
        .order_by(Decision.created_at.desc())
        .limit(1)
    )
    view["pending_decision_id"] = str(waiting) if waiting else None
    return view


class CreateIn(BaseModel):
    theme: str = "clean"
    about: str = Field(default="", max_length=1500)  # what the business does, in the owner's words
    sells: list[web.Item] = Field(default_factory=list, max_length=12)


@router.post("", status_code=201)
async def create_site(body: CreateIn, ctx: EditorDep) -> dict[str, Any]:
    """The free way: a full site from your brand, in a theme. Costs nothing."""
    return await _view(
        ctx,
        await web.create(
            ctx.session, ctx.business, theme=body.theme, user_id=ctx.user.id, about=body.about, sells=body.sells
        ),
    )


@router.get("")
async def list_sites(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(Site).order_by(Site.created_at))).scalars()
    return {
        "items": [await _view(ctx, s) for s in rows],
        "ways": ways.job_view(ways.JOBS["website"], ways.style_of(ctx.business)),
        # The looks a first website can start in, so a business with no site yet can still be shown the choice.
        "themes": {key: theme["label"] for key, theme in web.THEMES.items()},
    }


@router.get("/{site_id}")
async def get_site(site_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    return await _view(ctx, await web.get(ctx.session, site_id))


class EditIn(BaseModel):
    pages: list[dict[str, Any]] | None = None
    theme: str | None = None
    name: str | None = Field(default=None, max_length=200)
    logo_svg: str | None = Field(default=None, max_length=60_000)
    details: web.Details | None = None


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
        details=body.details,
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
    outcome = await web.propose_publish(ctx.session, ctx.business, site, ctx.services.settings.sites_url)
    return {"status": outcome.status, "decision_id": str(outcome.decision_id) if outcome.decision_id else None}


@router.post("/{site_id}/take-down")
async def take_down(site_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    """Off the internet at once, and kept as a draft. Putting it back asks again, like any publishing."""
    site = await web.get(ctx.session, site_id, lock=True)
    await web.take_down(ctx.session, ctx.business, site, ctx.user.id)
    return await _view(ctx, site)


@router.delete("/{site_id}", status_code=204)
async def remove_site(site_id: uuid.UUID, ctx: OwnerDep) -> None:
    """For good, with what it remembers of its visitors. Only once it is off the internet."""
    site = await web.get(ctx.session, site_id, lock=True)
    await web.remove(ctx.session, ctx.business, site, ctx.user.id)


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


def _elsewhere(request: Request) -> Response | None:
    """When sites have their own address (`PX_SITES_BASE_URL`), a site asked for on the cockpit's address is sent
    there, so a client's pages are never served on the address that holds the cockpit's sign-in cookie."""
    settings = _services(request).settings
    if not settings.sites_base_url or request.scope.get("site_host") is not None:
        return None
    sites, cockpit = urlsplit(settings.sites_url), urlsplit(settings.base_url)
    host = request.headers.get("host", "").lower()
    if sites.netloc.lower() == cockpit.netloc.lower() or host != cockpit.netloc.lower():
        return None
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(f"{settings.sites_url}{request.url.path}{query}", status_code=308)


MISSING_PAGE: dict[str, Any] = {
    "slug": "",
    "title": "Page not found",
    "sections": [
        {
            "type": "hero",
            "title": "This page is not here",
            "text": "It may have moved. Use the menu above, or write to us.",
            "button": "Get in touch",
        }
    ],
}


async def _render(
    request: Request, business_slug: str, page_slug: str, *, sent: bool = False, error: str = "", status: int = 200
) -> Response:
    from projectx.modules.gtm.growth.public import _form_token
    from projectx.modules.product.live_api import JS_VERSION, public_base
    from projectx.modules.product.live_nudges import SYSTEM_LINES

    services = _services(request)
    preview = request.query_params.get("preview") == "1"
    business, site, shown = await _live(services, business_slug, preview)
    page = next((p for p in shown["pages"] if p["slug"] == (page_slug or "home")), None)
    missing = page is None
    if page is None:  # an old link or a typing mistake: say so on the site itself, with its menu
        page, status = MISSING_PAGE, 404
    on_domain = request.scope.get("site_host") is not None
    base = "" if on_domain else f"/s/{business.slug}"
    ts = int(time.time())
    context = web.render_context(
        business,
        shown["name"],
        shown["settings"],
        shown["theme"],
        shown["pages"],
        page,
        shown["css"],
        base,
        public_base="" if preview or missing else public_base(request, services, business.slug),
        lang=str(shown.get("lang") or "en"),
    )
    context |= {
        "sent": sent,
        "form_error": error,
        "form_ts": ts,
        "form_token": _form_token(keys.signing(services.settings, "form"), site.id, ts),
    }
    # The living site: the page carries the same small script and the same hidden places for everyone. What a
    # visitor then sees in them comes from one small call, never from this page.
    if not preview and not missing and live.is_live(live.config(site.live), shown):
        context["live"] = {
            "ts": ts,
            "token": live.page_token(keys.signing(services.settings, "site"), site.id, ts),
            "js": JS_VERSION,
            "words": SYSTEM_LINES,
        }
    response = templates.TemplateResponse(request, "sites/site.html", context, status_code=status)
    if preview:
        response.headers["X-Robots-Tag"] = "noindex"
    cacheable = not preview and not missing and request.method in ("GET", "HEAD")
    response.headers["Cache-Control"] = "public, max-age=60" if cacheable else "no-store"
    return response


@public_router.get("/s/{business_slug}", include_in_schema=False)
async def site_home(business_slug: str, request: Request) -> Response:
    return _elsewhere(request) or await _render(request, business_slug, "home")


@public_router.get("/s/{business_slug}/", include_in_schema=False)
async def site_home_slash(business_slug: str, request: Request) -> Response:
    """An address typed with a slash at the end is the home page too."""
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(f"/s/{business_slug}{query}", status_code=308)


@public_router.get("/s/{business_slug}/{page_slug}", include_in_schema=False)
async def site_page(business_slug: str, page_slug: str, request: Request) -> Response:
    return _elsewhere(request) or await _render(request, business_slug, page_slug)


@public_router.post("/s/{business_slug}/contact", include_in_schema=False)
async def site_contact(business_slug: str, request: Request) -> Response:
    """The contact form: the visitor becomes a lead, and the message lands in Support to answer. When the site
    remembers the sender's browser, that memory joins the contact, so the team sees what they looked at."""
    from projectx.modules.gtm.crm.lifecycle import Cause, upsert_contact
    from projectx.modules.gtm.growth.public import form_token_valid
    from projectx.modules.ops.service import open_ticket
    from projectx.spine.identity.security import throttle
    from projectx.spine.ledger.service import Actor
    from projectx.spine.notifications.service import notify

    services = _services(request)
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_FORM_BYTES:
        return await _render(request, business_slug, "contact", error="That message is too long.", status=413)
    form = await request.form()
    business, site, _ = await _live(services, business_slug, False)
    ts = str(form.get("ts") or "0")
    genuine = form_token_valid(services.settings, str(form.get("tk") or ""), site.id, int(ts) if ts.isdigit() else 0)
    fresh = ts.isdigit() and 2 <= time.time() - int(ts) <= 86_400  # bots post instantly; stale forms expire
    if form.get("website") or not genuine or not fresh:
        return await _render(request, business_slug, "contact", sent=True)  # say thanks; keep nothing
    email = str(form.get("email") or "").strip()[:200]
    if "@" not in email:
        return await _render(
            request, business_slug, "contact", error="Please give an email address so we can reply.", status=422
        )
    address = request.client.host if request.client else None
    signal = request.headers.get("sec-gpc") == "1" or request.headers.get("dnt") == "1"
    message = str(form.get("message") or "")[:4000]
    async with services.db.tenant(business.id) as session:
        try:
            await throttle(
                session,
                f"site-form:{site.id}:{live._address_key(address, keys.signing(services.settings, 'address'))}",
                limit=10,
                window=timedelta(hours=1),
            )
        except RateLimited:
            return await _render(
                request,
                business_slug,
                "contact",
                error="Too many messages from here. Please wait a little and try again.",
                status=429,
            )
        loaded = await session.get(Business, business.id)
        assert loaded is not None
        ctx = await live.site_ctx(services, business_slug)
        alive = ctx is not None and ctx.site_id == site.id and ctx.live
        visitor = (
            await live.form_visitor(session, site.id, request.cookies.get(live.COOKIE))
            if alive and not signal
            else None
        )
        contact, _ = await upsert_contact(
            session,
            loaded,
            source="website",
            cause=Cause("website_form", site.id, Actor.public()),
            email=email,
            name=str(form.get("name") or "")[:120] or None,
            attribution=await live.attribution_for(session, business.id, visitor),
            attributes={"website_message": message},
        )
        seen: dict[str, Any] = {}
        if ctx is not None and ctx.site_id == site.id:
            seen = await live.join_contact(
                session, ctx, loaded, visitor, contact, about=str(form.get("about") or "")[:80], now=utcnow()
            )
        if seen.get("about"):
            contact.attributes = {**(contact.attributes or {}), "website_about": seen["about"]}
        who = str(form.get("name") or "") or "Someone"
        link = f"/gtm/contacts/{contact.id}"
        if message.strip():
            about = f"About {seen['about']}: " if seen.get("about") else ""
            first = message.strip().splitlines()[0]
            ticket = await open_ticket(
                session,
                loaded,
                subject=about + (first if len(first) <= 120 else first[:117].rsplit(" ", 1)[0] + "…"),
                body=message.strip(),
                contact_id=contact.id,
                channel="website",
                actor=Actor.public(),
                author_name=who[:120] if form.get("name") else "",
            )
            link = f"/support/{ticket.id}"
        await notify(
            session,
            business.id,
            kind="website.message",
            title=f"{who[:80]} wrote through your website",
            body=(f"About {seen['about']}. " if seen.get("about") else "") + message[:300],
            link=link,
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
            ours = {self.platform_host, urlsplit(services.settings.sites_url).hostname} if services else set()
            if host and host not in ours and services is not None:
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
