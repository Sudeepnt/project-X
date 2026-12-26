"""The living website's endpoints.

Public, on the site's own address (no sign-in): the script, the one small call it makes, and the files machines
read (robots.txt, sitemap.xml, llms.txt). Signed in, for the founder and the team: the switch and settings, the
words and their approval card, what visitors did as counts, what a contact looked at, and the list of offers.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, tuple_

from projectx.api.deps import BusinessContext, BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.modules.product import live, live_numbers, offers, site_files
from projectx.modules.product import website as web
from projectx.modules.product.live_nudges import BY_KEY, MAX_BUTTON, MAX_TEXT, MAX_VARIANTS, NOTICE_VERSION, NUDGES
from projectx.modules.product.live_nudges import SYSTEM_LINES as WORDS
from projectx.modules.product.models import Offer, Site, SiteVisitor
from projectx.services import Services
from projectx.spine.ledger.service import Actor

router = APIRouter(prefix="/api/v1/b/{business_id}/product", tags=["product: living website"])
public_router = APIRouter(tags=["public: living websites"])

_JS = (Path(__file__).resolve().parents[2] / "templates" / "sites" / "live.js").read_bytes()
JS_VERSION = hashlib.sha256(_JS).hexdigest()[:10]
_PRIVATE = {"Cache-Control": "private, no-store", "Vary": "Cookie", "X-Robots-Tag": "noindex"}
REFUSAL_KEPT_DAYS = 180


def _services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


# ---------------------------------------------------------------- public: the script and its one call


@public_router.get("/s/{business_slug}/_live.js", include_in_schema=False)
async def live_script(business_slug: str) -> Response:
    """The same small file for everyone, from the site's own address (the page allows no other script)."""
    return Response(
        _JS,
        media_type="text/javascript; charset=utf-8",
        headers={"Cache-Control": "public, max-age=86400", "X-Robots-Tag": "noindex"},
    )


def _answer(body: dict[str, Any], status: int = 200) -> JSONResponse:
    return JSONResponse(body, status_code=status, headers=_PRIVATE)


def _language(header: str | None) -> str | None:
    first = (header or "").split(",")[0].split(";")[0].strip().lower().split("-")[0]
    return first if first.isalpha() and 2 <= len(first) <= 3 else None


def caller_of(request: Request, business_slug: str) -> live.Caller:
    on_domain = request.scope.get("site_host") is not None
    headers = request.headers
    return live.Caller(
        cookie=request.cookies.get(live.COOKIE),
        user_agent=headers.get("user-agent", ""),
        address=request.client.host if request.client else None,  # the real peer, not a header a caller can set
        signal=headers.get("sec-gpc") == "1" or headers.get("dnt") == "1",
        country=headers.get("cf-ipcountry") or headers.get("x-vercel-ip-country"),
        language=_language(headers.get("accept-language")),
        prefetch="prefetch" in (headers.get("sec-purpose") or headers.get("purpose") or "").lower(),
        base="" if on_domain else f"/s/{business_slug}",
    )


def _same_site(request: Request) -> bool:
    """The call must come from the site's own pages: a browser says where a request comes from."""
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return False
    origin = request.headers.get("origin")
    return not origin or urlsplit(origin).netloc.lower() == request.headers.get("host", "").lower()


@public_router.post("/s/{business_slug}/_live", include_in_schema=False)
async def live_report(business_slug: str, request: Request) -> Response:
    """The one small call a page makes: what was looked at goes in, what to change for this visitor comes out.
    Never cached, never for anyone else; small, rate limited, and deaf to machines."""
    if not _same_site(request):
        return _answer({"v": 1, "live": False}, 403)
    declared = request.headers.get("content-length", "")
    if declared and (not declared.isdigit() or int(declared) > live.MAX_REPORT_BYTES):
        return _answer({"v": 1, "live": False, "detail": "That report is too large."}, 413)
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > live.MAX_REPORT_BYTES:
            return _answer({"v": 1, "live": False, "detail": "That report is too large."}, 413)
    services = _services(request)
    caller = caller_of(request, business_slug)
    try:
        outcome = await live.report(services, business_slug, raw, caller)
    except ValidationFailed:
        return _answer({"v": 1, "live": False, "detail": "That report can't be read."}, 400)
    response = _answer(outcome.answer, outcome.status)
    path = "/" if request.scope.get("site_host") is not None else f"/s/{business_slug}"
    if outcome.clear_cookie:
        response.delete_cookie(live.COOKIE, path=path)
    elif outcome.set_cookie:
        ctx = await live.site_ctx(services, business_slug)
        days = int(ctx.cfg.get("retention_days") or 90) if ctx else 90
        response.set_cookie(
            live.COOKIE,
            outcome.set_cookie,
            max_age=86_400 * (REFUSAL_KEPT_DAYS if outcome.set_cookie == live.REFUSED else days),
            httponly=True,
            samesite="lax",
            secure=services.settings.secure_cookies,
            path=path,
        )
    return response


# ---------------------------------------------------------------- public: what machines read


def public_base(request: Request, services: Services, business_slug: str) -> str:
    """The site's full address: its own domain when the request came in on one, else its place on ours."""
    host = request.scope.get("site_host")
    if host:
        return f"{'https' if services.settings.secure_cookies else request.url.scheme}://{host}"
    return f"{services.settings.sites_url}/s/{business_slug}"


async def _published(request: Request, business_slug: str) -> tuple[live.SiteCtx, str]:
    services = _services(request)
    ctx = await live.site_ctx(services, business_slug)
    if ctx is None:
        raise NotFound("Site not found")
    return ctx, public_base(request, services, business_slug)


_MACHINE = {"Cache-Control": "public, max-age=300"}


@public_router.get("/s/{business_slug}/robots.txt", include_in_schema=False)
async def site_robots(business_slug: str, request: Request) -> Response:
    _, base = await _published(request, business_slug)
    return PlainTextResponse(site_files.robots(base), headers=_MACHINE)


@public_router.get("/s/{business_slug}/sitemap.xml", include_in_schema=False)
async def site_sitemap(business_slug: str, request: Request) -> Response:
    ctx, base = await _published(request, business_slug)
    services = _services(request)
    async with services.db.tenant(ctx.business_id) as session:
        site = await session.get(Site, ctx.site_id)
    stamp = site.published_at.isoformat() if site is not None and site.published_at else None
    body = site_files.sitemap(base, list(ctx.published.get("pages") or []), stamp)
    return Response(body, media_type="application/xml", headers=_MACHINE)


@public_router.get("/s/{business_slug}/llms.txt", include_in_schema=False)
async def site_llms(business_slug: str, request: Request) -> Response:
    ctx, base = await _published(request, business_slug)
    pages = list(ctx.published.get("pages") or [])
    about = next((s.get("text") for s in (pages[0].get("sections") if pages else []) or [] if s.get("text")), "") or ""
    address = (ctx.published.get("settings") or {}).get("address")
    return PlainTextResponse(site_files.llms_txt(base, ctx.business_name, about, pages, address), headers=_MACHINE)


# ---------------------------------------------------------------- signed in: the switch, the settings, the words


def _today(ctx: BusinessContext) -> Any:
    try:
        return datetime.now(ZoneInfo(ctx.business.timezone)).date()
    except Exception:
        return utcnow().date()


async def _pending_words_card(ctx: BusinessContext, site: Site) -> uuid.UUID | None:
    from projectx.spine.decisions.models import Decision

    found: uuid.UUID | None = await ctx.session.scalar(
        select(Decision.id)
        .where(
            Decision.subject_id == site.id,
            Decision.action_type == web.PUBLISH,
            Decision.status == "pending",
            Decision.payload["only"].astext == "live",
        )
        .order_by(Decision.created_at.desc())
        .limit(1)
    )
    return found


async def live_view(ctx: BusinessContext, site: Site) -> dict[str, Any]:
    cfg = live.config(site.live)
    drafts = live.draft_lines(cfg)
    approved = live.approved_lines(site.published)
    on = live.switches(cfg)
    asks = live.needs_yes(cfg, ctx.business.country, None)
    facts = cfg.get("facts") or {}
    now = utcnow()
    if not site.published:
        state, say = "not_published", "Put your website live first. The living site works on your published pages."
    elif not cfg.get("on"):
        state, say = "off", "The living site is off. Every visitor sees your published pages as they are."
    elif approved is None:
        state, say = (
            "waiting_for_words",
            "Waiting for your yes to the words. Until then every visitor sees your published pages as they are.",
        )
    else:
        state, say = "on", "The living site is on."
    nudges = []
    for n in NUDGES:
        live_words = (approved or {}).get(n.key)
        if not n.has_words:
            status = "on" if on[n.key] else "off"
        elif not on[n.key]:
            status = "off"
        elif live_words is None:
            status = "needs_your_yes"
        elif live_words != drafts[n.key]:
            status = "changed_needs_your_yes"
        else:
            status = "approved"
        fact = None
        if n.fact:
            proved = live.fresh(facts.get(n.fact), now)
            fact = {
                "name": n.fact,
                "proved": proved,
                "value": facts[n.fact]["value"] if proved else None,
                "from_records": facts[n.fact].get("n") if proved else None,
                "say": f"Your records prove it: {facts[n.fact]['value']} (from {facts[n.fact].get('n')} answers)."
                if proved
                else "Your records don't prove this yet, so the line is not shown. It needs at least ten "
                "customer questions in the last 30 days, four in five answered in time.",
            }
        nudges.append(
            {
                "key": n.key,
                "title": n.title,
                "what": n.what,
                "where": n.slot,
                "who": n.who,
                "on": on[n.key],
                "has_words": n.has_words,
                "has_line": bool(n.text),
                "has_button": bool(n.button),
                "placeholders": sorted(n.placeholders) if n.has_words else [],
                "at_most": {"visits": n.max_visits or None, "pages_per_visit": n.max_views_per_visit or None},
                "draft": drafts.get(n.key),
                "approved": live_words,
                "status": status,
                "fact": fact,
            }
        )
    changed = any(n["status"] in ("needs_your_yes", "changed_needs_your_yes") for n in nudges)
    pending = await _pending_words_card(ctx, site) if site.published else None
    return {
        "v": 1,
        "site_id": str(site.id),
        "on": bool(cfg.get("on")),
        "ready": approved is not None,
        "state": state,
        "say": say,
        "settings": {
            "consent": cfg.get("consent"),
            "asks_first": asks,
            "consent_say": "Every visitor is asked before the site remembers them."
            if asks
            else "Visitors are told in the footer that the site remembers what they looked at, and can switch it "
            "off. Visitors from countries where the law needs a yes are asked first.",
            "retention_days": int(cfg.get("retention_days") or 90),
            "holdout_percent": int(cfg.get("holdout_percent") or 0),
        },
        "limits": {
            "retention_days": list(live.RETENTION_RANGE),
            "holdout_percent": list(live.HOLDOUT_RANGE),
            "wordings": MAX_VARIANTS,
            "line": MAX_TEXT,
            "button": MAX_BUTTON,
        },
        "nudges": nudges,
        "words_changed": changed,
        "pending_decision_id": str(pending) if pending else None,
        "always_says": [{"key": k, "text": WORDS[k]} for k in WORDS],
        "notice_version": NOTICE_VERSION,
    }


@router.get("/sites/{site_id}/live")
async def get_live(site_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """The living site: is it on, the privacy settings, every nudge with its words and whether they are approved."""
    return await live_view(ctx, await web.get(ctx.session, site_id))


class LiveIn(BaseModel):
    on: bool | None = None
    consent: Literal["auto", "always"] | None = None
    retention_days: int | None = Field(default=None, ge=live.RETENTION_RANGE[0], le=live.RETENTION_RANGE[1])
    holdout_percent: int | None = Field(default=None, ge=live.HOLDOUT_RANGE[0], le=live.HOLDOUT_RANGE[1])
    nudges: dict[str, bool] | None = None
    lines: dict[str, list[dict[str, str]]] | None = None


async def _propose_words(ctx: BusinessContext, site: Site) -> dict[str, Any]:
    pending = await _pending_words_card(ctx, site)
    if pending is not None:
        return {"status": "waiting_for_approval", "decision_id": str(pending)}
    outcome = await web.propose_live_words(ctx.session, ctx.business, site, ctx.services.settings.sites_url)
    return {"status": outcome.status, "decision_id": str(outcome.decision_id) if outcome.decision_id else None}


@router.patch("/sites/{site_id}/live")
async def edit_live(site_id: uuid.UUID, body: LiveIn, ctx: EditorDep) -> dict[str, Any]:
    """Change the living site. Switching off, switching a nudge off and tightening privacy act at once (they only
    ever show less). Switching on, remembering for longer and asking less often are the owner's. New or changed
    words are saved as a draft: visitors see them only after the card from `/live/publish` is approved."""
    site = await web.get(ctx.session, site_id, lock=True)
    cfg = live.config(site.live)
    new = dict(cfg)
    turning_on = body.on is True and not cfg.get("on")
    loosening = (
        turning_on
        or (body.consent == "auto" and cfg.get("consent") == "always")
        or (body.retention_days is not None and body.retention_days > int(cfg.get("retention_days") or 90))
    )
    if loosening:
        ctx.require("owner")
    if turning_on and not site.published:
        raise ValidationFailed("Put your website live first. The living site works on your published pages.")
    for name in ("on", "consent", "retention_days", "holdout_percent"):
        value = getattr(body, name)
        if value is not None:
            new[name] = value
    if body.nudges is not None:
        unknown = sorted(set(body.nudges) - set(BY_KEY))
        if unknown:
            raise ValidationFailed(f"There is no nudge called {unknown[0][:40]!r}")
        new["nudges"] = {**(cfg.get("nudges") or {}), **body.nudges}
    if body.lines is not None:
        kept = dict(cfg.get("lines") or {})
        fresh = {k: v for k, v in body.lines.items() if v}
        for key in body.lines:
            if key not in BY_KEY or not BY_KEY[key].has_words:
                raise ValidationFailed(f"There is no line called {key[:40]!r}")
            kept.pop(key, None)  # an empty list puts the standard words back
        new["lines"] = {**kept, **live.check_lines(fresh)}
    decision = None
    if turning_on:
        new["facts"] = await live.measure_facts(ctx.session, ctx.business_id, utcnow())
    site.live = new
    if turning_on and live.approved_lines(site.published) is None:
        decision = await _propose_words(ctx, site)  # the first yes: every line, word for word, on one card
    await web._event(ctx.session, site, "live_changed", Actor.user(ctx.user.id))
    live.forget_ctx(ctx.business.slug)
    view = await live_view(ctx, site)
    return {**view, "decision": decision}


@router.post("/sites/{site_id}/live/publish")
async def publish_live_words(site_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    """Send the draft words for a yes. What a site says to a visitor is public, so it becomes a decision card that
    shows every line; nothing changes for visitors until it is approved, and it can be undone."""
    site = await web.get(ctx.session, site_id)
    if not site.published:
        raise ValidationFailed("Put your website live first. The living site works on your published pages.")
    cfg = live.config(site.live)
    if live.approved_lines(site.published) == live.draft_lines(cfg) and await _pending_words_card(ctx, site) is None:
        raise ValidationFailed("These words are already approved. Change a line first.")
    return await _propose_words(ctx, site)


_AS = {
    "new": "Someone on their first visit",
    "interested": "Someone on their first visit who read about a service",
    "returning": "Someone who came back",
    "returning_interested": "Someone who came back after reading about a service",
    "enquired": "Someone who already wrote to you",
}


@router.get("/sites/{site_id}/live/preview")
async def preview_live(
    site_id: uuid.UUID,
    ctx: BusinessDep,
    as_: str = Query(default="returning_interested", alias="as"),
    page: str = "home",
    offer: str | None = None,
    words: Literal["draft", "approved"] = "draft",
) -> dict[str, Any]:
    """What an example visitor would see, worked out by the same code that answers real visitors. With
    `words=draft` it uses the words as last edited (to look before asking for a yes)."""
    site = await web.get(ctx.session, site_id)
    source = site.published or {"pages": site.pages, "name": site.name}
    pages = {str(p.get("slug")): p for p in source.get("pages") or []}
    if as_ not in _AS:
        raise ValidationFailed(f"Choose one of: {', '.join(_AS)}")
    if page not in pages:
        raise NotFound("Page not found")
    found = {o["key"]: o for o in offers.offers_in(list(pages.values()))}
    interest = offer if offer in found else next(iter(found), None)
    cfg = live.config(site.live)
    lines = live.draft_lines(cfg) if words == "draft" else (live.approved_lines(site.published) or {})
    seen = live.Seen(
        visitor="preview",
        visits=2 if as_.startswith("returning") or as_ == "enquired" else 1,
        views=1,
        interest=interest if as_ in ("interested", "returning_interested", "enquired") else None,
        enquired=as_ == "enquired",
    )
    changes = live.choose(
        page=pages[page],
        offers=found,
        lines=lines,
        on=live.switches(cfg),
        facts=cfg.get("facts") or {},
        seen=seen,
        base="",
        business_name=str(source.get("name") or site.name),
        now=utcnow(),
    )
    return {
        "as": as_,
        "who": _AS[as_],
        "choices": [{"as": k, "who": v} for k, v in _AS.items()],
        "page": page,
        "offer": found[interest]["name"] if interest and seen.interest else None,
        "words": words,
        "changes": [
            {**c, "title": BY_KEY[c["nudge"]].title, "what": BY_KEY[c["nudge"]].what, "where": BY_KEY[c["nudge"]].slot}
            for c in changes
        ],
        "say": "Nothing changes: this visitor sees your published page as it is." if not changes else None,
    }


# ---------------------------------------------------------------- signed in: what visitors did


@router.get("/sites/{site_id}/live/numbers")
async def get_live_numbers(site_id: uuid.UUID, ctx: BusinessDep, days: int = 30) -> dict[str, Any]:
    """Counts only: views, visitors, who came back, what interested them, which line was followed by an enquiry.
    Nobody can be found from these numbers."""
    site = await web.get(ctx.session, site_id)
    return await live_numbers.numbers(ctx.session, site, days, _today(ctx))


@router.get("/sites/{site_id}/live/contacts")
async def live_contacts(
    site_id: uuid.UUID, ctx: BusinessDep, limit: int | None = None, cursor: str | None = None
) -> dict[str, Any]:
    """People who gave their details and whose visits the site remembers, most recent first. A visitor appears here
    only after sending the contact form."""
    from projectx.spine.twin.models import Contact

    site = await web.get(ctx.session, site_id)
    size = clamp_limit(limit)
    query = (
        select(SiteVisitor, Contact)
        .join(Contact, Contact.id == SiteVisitor.contact_id)
        .where(SiteVisitor.site_id == site.id, Contact.erased_at.is_(None))
        .order_by(SiteVisitor.last_seen_at.desc(), SiteVisitor.id.desc())
        .limit(size + 1)
    )
    if cursor:
        at, row_id = decode_cursor(cursor)
        query = query.where(tuple_(SiteVisitor.last_seen_at, SiteVisitor.id) < (at, row_id))
    rows = (await ctx.session.execute(query)).all()
    more = len(rows) > size
    rows = rows[:size]
    names = {o["key"]: o["name"] for o in offers.offers_in(list((site.published or {}).get("pages") or []))}
    items, seen = [], set()
    for visitor, contact in rows:
        if contact.id in seen:
            continue  # the same person on a second browser: one line, their most recent
        seen.add(contact.id)
        items.append(
            {
                "contact_id": str(contact.id),
                "name": contact.name,
                "email": contact.email,
                "stage": contact.stage,
                "visits": visitor.visits,
                "last_seen_at": visitor.last_seen_at.isoformat(),
                "enquired_at": visitor.enquired_at.isoformat() if visitor.enquired_at else None,
                "looked_at": [names[k] for k in live.closely(visitor.memory or {}, names)],
            }
        )
    return {
        "items": items,
        "next_cursor": encode_cursor(rows[-1][0].last_seen_at, rows[-1][0].id) if more and rows else None,
    }


@router.get("/sites/{site_id}/live/contacts/{contact_id}")
async def contact_looked_at(site_id: uuid.UUID, contact_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """What one contact looked at on the website before and after they wrote."""
    site = await web.get(ctx.session, site_id)
    rows = list(
        (
            await ctx.session.execute(
                select(SiteVisitor).where(SiteVisitor.site_id == site.id, SiteVisitor.contact_id == contact_id)
            )
        ).scalars()
    )
    seen = live_numbers.looked_at(rows, site)
    for name in ("first_seen_at", "last_seen_at", "enquired_at"):
        seen[name] = seen[name].isoformat() if seen[name] else None
    return {
        "contact_id": str(contact_id),
        "remembered": bool(rows),
        "say": None
        if rows
        else "The website remembers nothing about this person. They may not have come through the website, may have "
        "asked not to be remembered, or their visits are older than you keep.",
        **seen,
    }


@router.delete("/sites/{site_id}/live/visitors")
async def forget_visitors(site_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    """Forget every visitor now. The counts stay: they never held anyone."""
    site = await web.get(ctx.session, site_id, lock=True)
    forgotten = await live.forget_everyone(ctx.session, site.id)
    await web._event(ctx.session, site, "visitors_forgotten", Actor.user(ctx.user.id))
    return {"forgotten": forgotten}


# ---------------------------------------------------------------- signed in: what the business sells


class OfferIn(BaseModel):
    buy: str | None = None
    buy_url: str | None = Field(default=None, max_length=500)
    kind: str | None = None
    active: bool | None = None


async def _offers(ctx: BusinessContext) -> dict[str, Any]:
    rows = (
        await ctx.session.execute(select(Offer).order_by(Offer.active.desc(), Offer.position, Offer.name))
    ).scalars()
    return {
        "items": [offers.view(o) for o in rows],
        "buy": [
            {"key": "ask", "label": "They ask you"},
            {"key": "book", "label": "They book a time"},
            {"key": "pay", "label": "They pay online"},
        ],
        "kinds": list(offers.KINDS),
    }


@router.get("/offers")
async def list_offers(ctx: BusinessDep) -> dict[str, Any]:
    """What the business sells, one list. Filled from the published website and the brand book."""
    return await _offers(ctx)


class SellIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1500)
    price: str = Field(default="", max_length=60)


@router.post("/offers", status_code=201)
async def add_offer(body: SellIn, ctx: EditorDep) -> dict[str, Any]:
    """Add something the business sells. It goes on the draft of the website, and visitors (and this list) have it
    once the change is put live, which waits for the owner's yes."""
    site = await ctx.session.scalar(
        select(Site).order_by(Site.published_at.desc().nulls_last(), Site.created_at).limit(1).with_for_update()
    )
    if site is None:
        raise ValidationFailed("Make your website first. What you sell is shown there.")
    item = web.Item(title=body.name.strip(), text=body.description.strip(), price=body.price.strip())
    if not item.title:
        raise ValidationFailed("Give it a name")
    await web.add_offer(ctx.session, site, item, ctx.user.id)
    return {"site_id": str(site.id), "status": "draft"}


@router.post("/offers/refresh")
async def refresh_offers(ctx: EditorDep) -> dict[str, Any]:
    """Read the published website and the brand book again."""
    site = await ctx.session.scalar(
        select(Site).where(Site.status == "published").order_by(Site.published_at.desc().nulls_last()).limit(1)
    )
    brand = await web._brand(ctx.session, ctx.business)
    pages = list((site.published or {}).get("pages") or []) if site is not None else []
    await offers.sync(ctx.session, ctx.business_id, pages, brand["offer"].get("products") or [])
    return await _offers(ctx)


@router.patch("/offers/{offer_id}")
async def edit_offer(offer_id: uuid.UUID, body: OfferIn, ctx: EditorDep) -> dict[str, Any]:
    """How an offer is bought and where, its kind, and whether it is still offered. Its name and price come from
    the website, so they change there."""
    row = await offers.edit(
        ctx.session, offer_id, buy=body.buy, buy_url=body.buy_url, kind=body.kind, active=body.active
    )
    await ctx.session.flush()
    return offers.view(row)
