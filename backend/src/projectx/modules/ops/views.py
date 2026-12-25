"""Small shapes the Work screens read, shared by the ops routes: the name beside an id, and a help article."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.ops.models import Article
from projectx.spine.twin.models import Contact, Deal


async def customer_names(session: AsyncSession, contact_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """The name to show for each customer: the person and their company. Erased people have none."""
    ids = {c for c in contact_ids if c is not None}
    if not ids:
        return {}
    rows = await session.execute(
        select(Contact.id, Contact.name, Contact.company).where(Contact.id.in_(ids), Contact.erased_at.is_(None))
    )
    return {
        cid: (f"{name}, {company}" if name and company and name != company else (name or company))
        for cid, name, company in rows.all()
        if name or company
    }


async def deal_names(session: AsyncSession, deal_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    ids = {d for d in deal_ids if d is not None}
    if not ids:
        return {}
    rows = await session.execute(select(Deal.id, Deal.title).where(Deal.id.in_(ids)))
    return {row[0]: row[1] for row in rows.all()}


def article_view(a: Article) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "title": a.title,
        "body": a.body,
        "published": a.published,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
    }
