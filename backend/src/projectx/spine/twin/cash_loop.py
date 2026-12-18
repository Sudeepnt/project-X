"""The cash loop as one path: Client → Deal → Proposal → Contract → Project → Invoice → Payment.

Each department makes its own object when a deal moves (Sales writes the proposal, Legal drafts the contract and
Delivery opens the project when the deal is won, Finance invoices it), each in its own job and in no fixed order. So
the links between consecutive objects are filled in here, by whichever of them is made last:

- a contract records the proposal it came from (the one whose quote the customer accepted, else the newest);
- a project records the contract it is done under (the deal's newest customer contract);
- an invoice records the project it bills (the deal's project);
- a payment records the invoice it paid (set where the money is matched, `finance.service.apply_payment`).

`tie()` takes a lock per deal, so two jobs tying the same deal at once run one after the other, and the second sees
what the first made. It only fills links that are empty: a link set by hand is never overwritten.
"""

from __future__ import annotations

import uuid

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

PATH: tuple[str, ...] = ("client", "deal", "proposal", "contract", "project", "invoice", "payment")


def _lock_key(deal_id: uuid.UUID) -> int:
    return (deal_id.int & ((1 << 63) - 1)) or 1


async def tie(session: AsyncSession, deal_id: uuid.UUID | None) -> None:
    """Fill in the empty links between one deal's proposal, contract, project and invoices."""
    if deal_id is None:
        return
    from projectx.modules.finance.models import Invoice
    from projectx.modules.finance.selling import Quote
    from projectx.modules.gtm.sales import SalesProposal
    from projectx.modules.legal.models import Contract
    from projectx.modules.ops.models import Project

    await session.execute(select(func.pg_advisory_xact_lock(_lock_key(deal_id))))
    proposal_id = await session.scalar(
        select(SalesProposal.id)
        .outerjoin(Quote, Quote.id == SalesProposal.quote_id)
        .where(SalesProposal.deal_id == deal_id)
        .order_by(case((Quote.status == "accepted", 0), else_=1), SalesProposal.created_at.desc())
        .limit(1)
    )
    contract = await session.scalar(
        select(Contract)
        .where(Contract.deal_id == deal_id, Contract.kind == "customer", Contract.status != "terminated")
        .order_by(Contract.created_at.desc())
        .limit(1)
    )
    if contract is not None and contract.proposal_id is None and proposal_id is not None:
        contract.proposal_id = proposal_id
    project = await session.scalar(select(Project).where(Project.deal_id == deal_id).limit(1))
    if project is not None and project.contract_id is None and contract is not None:
        project.contract_id = contract.id
    if project is not None:
        for inv in (
            await session.execute(select(Invoice).where(Invoice.deal_id == deal_id, Invoice.project_id.is_(None)))
        ).scalars():
            inv.project_id = project.id
    await session.flush()
