"""Staff: the build sequence's seven gates, Company Zero's pass mark, platform facts, and the platform's numbers."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from projectx.api.deps import AuthDep, ServicesDep
from projectx.kernel.errors import Forbidden, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine import platform_numbers, stages
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/platform", tags=["platform (staff)"])


def _staff(auth: AuthDep) -> None:
    if not auth.user.is_staff:
        raise Forbidden("Staff only")


@router.get("/stages")
async def get_stages(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    return await stages.gates(services)


class FactIn(BaseModel):
    value: str = Field(min_length=1, max_length=300)


@router.put("/facts/{key}")
async def set_fact(key: str, body: FactIn, auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    if key not in stages.FACTS:
        raise ValidationFailed(f"Known facts: {', '.join(stages.FACTS)}")
    async with services.db.session() as session:
        if key == "company_zero":  # the gates read this business's records: a wrong id would break every reading
            try:
                found = await session.get(Business, uuid.UUID(body.value))
            except ValueError:
                found = None
            if found is None or found.status != "active":
                raise ValidationFailed("Pick a business that is on the platform", extra={"field": "value"})
        row = await session.get(stages.PlatformFact, key)
        if row is None:
            session.add(stages.PlatformFact(key=key, value=body.value, set_by=auth.user.id, set_at=utcnow()))
        else:
            row.value, row.set_by, row.set_at = body.value, auth.user.id, utcnow()
    return {"key": key, "value": body.value}


@router.get("/numbers")
async def numbers(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    return await platform_numbers.compute(services, utcnow())
