"""Leave any time with everything: one download holding every record a business has on the platform.

A zip with one JSON Lines file per table (every row that belongs to the business), the full ledger, and a
manifest saying what each file is. Secrets are left out on purpose: the vault's sealed keys can't be used
outside the platform, and tokens for connected tools should be re-issued, not carried around. Files kept in
storage are listed with their keys so they can be fetched.
"""

from __future__ import annotations

import io
import uuid
import zipfile
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import orjson
from sqlalchemy import text

from projectx.db.base import Base
from projectx.db.registry import load_all_models
from projectx.db.rls import RLS_EXEMPT, tenant_tables
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.ledger.service import Actor, append

LEFT_OUT = {
    "vault_secrets": "sealed secrets; reconnect tools and re-enter keys on the new system",
    "vault_keys": "the keys that seal those secrets",
}
SHARED_BUT_YOURS = ("memberships",)  # exempt from row-level security, so filtered by business id explicitly


def _default(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, uuid.UUID | Decimal):
        return str(value)
    if isinstance(value, bytes | memoryview):
        return None  # binary columns (search vectors, embeddings) are derived and rebuilt on import
    return str(value)


def export_tables() -> list[str]:
    load_all_models()
    names = [t for t in tenant_tables(Base.metadata) if t not in LEFT_OUT]
    return sorted({*names, *[t for t in SHARED_BUT_YOURS if t in RLS_EXEMPT]})


async def build(services: Services, business_id: uuid.UUID, actor: Actor) -> tuple[str, bytes]:
    """The archive's file name and bytes. Built in memory: fine for the businesses on the platform today."""
    buffer = io.BytesIO()
    counts: dict[str, int] = {}
    async with services.db.tenant(business_id) as session:
        business = (
            (await session.execute(text("SELECT * FROM businesses WHERE id = :b"), {"b": business_id})).mappings().one()
        )
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("business.json", orjson.dumps(dict(business), default=_default, option=orjson.OPT_INDENT_2))
            for table in export_tables():
                rows = (
                    await session.execute(text(f'SELECT * FROM "{table}" WHERE business_id = :b'), {"b": business_id})  # noqa: S608
                ).mappings()
                lines = [orjson.dumps(dict(r), default=_default) for r in rows]
                counts[table] = len(lines)
                if lines:
                    z.writestr(f"tables/{table}.jsonl", b"\n".join(lines) + b"\n")
            manifest = {
                "format": "projectx-export/1",
                "business_id": str(business_id),
                "exported_at": utcnow().isoformat(),
                "tables": counts,
                "left_out": LEFT_OUT,
                "how_to_read": "One JSON object per line. Amounts are in minor units (cents, paise). Times are UTC. "
                "Ids link rows across files. ledger_events is the full history, in order.",
            }
            z.writestr("manifest.json", orjson.dumps(manifest, option=orjson.OPT_INDENT_2))
        await append(
            session,
            business_id=business_id,
            type="spine.business.exported",
            actor=actor,
            subject=("business", business_id),
            data={"tables": len(counts), "rows": sum(counts.values())},
        )
    slug = str(business["slug"] or business_id)
    return f"{slug}-export-{utcnow():%Y%m%d}.zip", buffer.getvalue()
