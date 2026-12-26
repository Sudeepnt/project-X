"""Staff endpoints: the four open questions measured, and the lawyer's answer per country for the desk."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AuthDep, ServicesDep, SessionDep
from projectx.kernel.errors import Forbidden
from projectx.spine import open_questions as oq

router = APIRouter(prefix="/api/v1", tags=["open questions"])


def _staff(auth: Any) -> None:
    if not auth.user.is_staff:
        raise Forbidden("Staff only")


class StructureIn(BaseModel):
    status: str
    counsel: str = Field(default="", max_length=200)
    liability_note: str = Field(default="", max_length=4000)
    notes: str = Field(default="", max_length=4000)
    fee_model: str | None = Field(default=None, max_length=4000)


@router.get("/platform/health")
async def platform_health(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    """Is our own engine well: each check with what it says and what to do."""
    _staff(auth)
    from projectx.spine import platform_health as health

    return health.view(await health.checks(services))


@router.get("/open-questions")
async def open_questions(auth: AuthDep, services: ServicesDep) -> dict[str, Any]:
    _staff(auth)
    return await oq.report(services)


@router.get("/desk/country-structures")
async def structures(auth: AuthDep, session: SessionDep) -> dict[str, Any]:
    _staff(auth)
    rows = (await session.execute(select(oq.DeskCountryStructure).order_by(oq.DeskCountryStructure.country))).scalars()
    return {
        "default_structure": oq.DEFAULT_FEE_MODEL,
        # every country with a professional or a case, so the ones no lawyer has answered for stand out
        "countries": (await oq.desk(session))["countries"],
        "items": [
            {
                "country": r.country,
                "status": r.status,
                "counsel": r.counsel,
                "confirmed_on": r.confirmed_on.isoformat() if r.confirmed_on else None,
                "fee_model": r.fee_model,
                "liability_note": r.liability_note,
                "notes": r.notes,
            }
            for r in rows
        ],
    }


@router.put("/desk/country-structures/{country}")
async def set_structure(country: str, body: StructureIn, auth: AuthDep, session: SessionDep) -> dict[str, Any]:
    _staff(auth)
    r = await oq.set_structure(session, country, user_id=auth.user.id, **body.model_dump())
    return {"country": r.country, "status": r.status, "counsel": r.counsel}
