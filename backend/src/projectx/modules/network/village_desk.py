"""The village from the operations side: what a Project X person sees.

Founders see the village as a market. The people who run the help queues see the same place as their round: every
client business is a house, and what waits there shows on it. The rules of the bench hold here too:
- an operator sees the businesses they look after and what the queue already shows them (which business, which kind
  of work, how long it has waited), never the work itself until they claim it;
- staff see the same numbers for every business, plus what only staff do: check new members, settle disputes, and
  see how the team is doing.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from projectx.kernel.errors import Forbidden
from projectx.kernel.time import utcnow
from projectx.modules.network import village
from projectx.modules.network.village_models import VillageMember
from projectx.services import Services
from projectx.spine.bench import service as bench
from projectx.spine.bench.models import BenchQueueItem, Operator, OperatorAssignment
from projectx.spine.tenancy.models import Business

URGENT = 30  # queue priority at or below this is urgent (lower comes first)
TEAM_DAYS = 30


async def desk(services: Services, user_id: uuid.UUID, is_staff: bool) -> dict[str, Any]:
    now = utcnow()
    async with services.db.session() as session:
        op = await session.scalar(select(Operator).where(Operator.user_id == user_id, Operator.status == "active"))
        if op is None and not is_staff:
            raise Forbidden("This is for Project X people")
        queue = await bench.queue(session, op, services.settings) if op else []
        assigned = (await session.scalars(select(OperatorAssignment))).all()
        people = {o.id: o.display_name for o in (await session.scalars(select(Operator))).all()}

        waiting: dict[uuid.UUID, list[tuple[int, int, bool]]] = {}  # business -> (priority, minutes, claimed)
        if is_staff:
            rows = (await session.scalars(select(BenchQueueItem).where(BenchQueueItem.status != "closed"))).all()
            for r in rows:
                minutes = int((now - r.created_at).total_seconds() // 60)
                waiting.setdefault(r.business_id, []).append((r.priority, minutes, r.status == "claimed"))
        else:
            for q in queue:
                waiting.setdefault(uuid.UUID(q["business_id"]), []).append(
                    (q["priority"], q["waiting_minutes"], q["status"] == "claimed")
                )
        roles: dict[uuid.UUID, dict[str, uuid.UUID]] = {}
        for a in assigned:
            roles.setdefault(a.business_id, {})[a.role] = a.operator_id
        round_ = {bid for bid, r in roles.items() if is_staff or (op and op.id in r.values())}
        businesses = (
            await session.scalars(
                select(Business)
                .where(Business.id.in_(round_ | set(waiting)))
                .order_by(Business.created_at, Business.id)
            )
        ).all()
        houses = []
        for b in businesses:
            work, who = waiting.get(b.id, []), roles.get(b.id, {})
            open_ = [w for w in work if not w[2]]
            houses.append(
                {
                    "business_id": str(b.id),
                    "name": b.name,
                    "role": next((k for k, v in who.items() if op and v == op.id), None),
                    "operator": people.get(who["primary"]) if "primary" in who else None,
                    "backup": people.get(who["backup"]) if "backup" in who else None,
                    "waiting": len(open_),
                    "in_hand": len(work) - len(open_),
                    "oldest_minutes": max((w[1] for w in open_), default=0),
                    "urgent": sum(1 for w in open_ if w[0] <= URGENT),
                }
            )
        out: dict[str, Any] = {
            "me": {
                "name": op.display_name if op else None,
                "operator": op is not None,
                "staff": is_staff,
                "capacity": op.capacity if op else None,
            },
            "houses": houses,
            "queue": queue,
        }
        if not is_staff:
            return out
        checks = (
            await session.scalars(
                select(VillageMember).where(VillageMember.verification == "pending").order_by(VillageMember.updated_at)
            )
        ).all()
        out["checks"] = [village.card_view(m, own=True) for m in checks]
        out["team"] = await bench.scorecard(session, now - timedelta(days=TEAM_DAYS))
        out["team_days"] = TEAM_DAYS
    disputes = await village.disputes(services)
    ids = {uuid.UUID(d[k]) for d in disputes for k in ("buyer_business_id", "seller_business_id")}
    async with services.db.session() as session:
        names = {
            m.business_id: m.name
            for m in (await session.scalars(select(VillageMember).where(VillageMember.business_id.in_(ids)))).all()
        }
    out["disputes"] = [
        {
            **d,
            "buyer": names.get(uuid.UUID(d["buyer_business_id"])),
            "seller": names.get(uuid.UUID(d["seller_business_id"])),
        }
        for d in disputes
    ]
    return out


__all__ = ["desk"]
