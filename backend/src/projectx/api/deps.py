"""Request dependencies.

``BusinessDep`` is the workhorse: it checks the signed-in user is a member of the business in the
URL, opens one transaction with the tenant context set (so row-level security applies), and
commits it *before* the response is sent (``scope="function"``), so a failed commit is never
reported to the client as success.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.db.database import set_tenant
from projectx.kernel import keys
from projectx.kernel.errors import Forbidden, NotFound, Unauthorized
from projectx.kernel.tasks import asked_by_person
from projectx.services import Services
from projectx.spine.identity.models import User
from projectx.spine.identity.security import csrf_valid
from projectx.spine.identity.service import SESSION_COOKIE, AuthContext, resolve_session
from projectx.spine.tenancy.areas import may_open
from projectx.spine.tenancy.models import Business
from projectx.spine.tenancy.service import get_membership, role_at_least

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


ServicesDep = Annotated[Services, Depends(get_services)]


async def db_session(services: ServicesDep) -> AsyncIterator[AsyncSession]:
    async with services.db.session() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(db_session, scope="function")]


def client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


async def optional_auth(request: Request, services: ServicesDep) -> AuthContext | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    async with services.db.session() as session:
        return await resolve_session(session, token, services.settings)


async def require_auth(
    request: Request, services: ServicesDep, auth: Annotated[AuthContext | None, Depends(optional_auth)]
) -> AuthContext:
    if auth is None:
        raise Unauthorized()
    if request.method not in _SAFE_METHODS and not csrf_valid(
        auth.token_hash, request.headers.get("x-csrf-token"), keys.checking(services.settings, "session")
    ):
        raise Forbidden("Missing or invalid CSRF token. Reload the page and try again.", code="csrf_failed")
    return auth


AuthDep = Annotated[AuthContext, Depends(require_auth)]
OptionalAuthDep = Annotated[AuthContext | None, Depends(optional_auth)]


# Said to someone who may look but not do this.
NEEDS = {
    "editor": "You can look at this but not change it. The owner can let you.",
    "admin": "Only the owner or an admin can do this.",
    "owner": "Only the owner can do this.",
}


@dataclass
class BusinessContext:
    session: AsyncSession
    business: Business
    user: User
    role: str
    services: Services
    areas: list[str] | None = None  # the departments this person may open; None: the whole business

    @property
    def business_id(self) -> uuid.UUID:
        return self.business.id

    def require(self, minimum: str) -> None:
        if not role_at_least(self.role, minimum):
            raise Forbidden(NEEDS[minimum])


@asynccontextmanager
async def opened(
    services: Services, business_id: uuid.UUID, user: User, request: Request, *, present: bool = True
) -> AsyncIterator[BusinessContext]:
    """One member's request to one business: are they in it, is this address theirs, and a transaction that sees only
    this business. `present`: the person is at the screen, so the time counts as theirs (not for a program's key)."""
    async with services.db.sessionmaker() as session, session.begin():
        membership = await get_membership(session, user.id, business_id)
        business = await session.get(Business, business_id) if membership else None
        if membership is None or business is None or business.status == "deleted":
            raise NotFound("Business not found")
        address = request.url.path.partition(f"/b/{business_id}")[2]
        if membership.areas and not may_open(membership.areas, address):
            raise Forbidden("Your access doesn't cover this part of the business. Ask the owner.", code="area_closed")
        await set_tenant(session, business_id)
        token = asked_by_person.set(request.method not in _SAFE_METHODS)
        try:
            yield BusinessContext(
                session=session,
                business=business,
                user=user,
                role=membership.role,
                services=services,
                areas=membership.areas or None,
            )
            # (A route that commits by itself has ended the transaction, and nothing more can be written in it.)
            background = not present or request.headers.get("x-px-background") == "1"
            if not background and session.in_transaction():  # founder minutes: time active in the product
                from projectx.kernel.time import today_in
                from projectx.spine.dashboard import touch

                # Last, so a slow page doesn't hold this person's row and make their other requests wait for it.
                await touch(session, business_id, user.id, today_in(business.timezone))
        finally:
            asked_by_person.reset(token)


async def business_context(
    business_id: uuid.UUID, auth: AuthDep, services: ServicesDep, request: Request
) -> AsyncIterator[BusinessContext]:
    async with opened(services, business_id, auth.user, request) as ctx:
        yield ctx


BusinessDep = Annotated[BusinessContext, Depends(business_context, scope="function")]


def require_role(minimum: str) -> Callable[[BusinessContext], Coroutine[Any, Any, BusinessContext]]:
    async def checker(ctx: BusinessDep) -> BusinessContext:
        ctx.require(minimum)
        return ctx

    return checker


EditorDep = Annotated[BusinessContext, Depends(require_role("editor"))]
AdminDep = Annotated[BusinessContext, Depends(require_role("admin"))]
OwnerDep = Annotated[BusinessContext, Depends(require_role("owner"))]
