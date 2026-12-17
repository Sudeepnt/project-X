"""The success share (blueprint §12): a small percentage of revenue collected through the platform, with a cap.

Only money that came in through a payment link on the platform counts (Stripe, Razorpay, Dodo, ...); payments the
founder records by hand never do. The money lands in the business's own account; we invoice our share. Zero unless
`PX_SUCCESS_SHARE_BPS` is set; the monthly cap is per currency (`PX_SUCCESS_SHARE_CAP_MINOR`, e.g. {"USD": 50000}).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select

from projectx.kernel.time import utcnow
from projectx.spine.bus import BusContext, on
from projectx.spine.desk.models import PlatformCharge
from projectx.spine.desk.service import charge
from projectx.spine.twin.models import Payment

# The accounting apps are here too: a payment the accountant typed in there didn't come through us.
NOT_THROUGH_PLATFORM = {"manual", "import", "cash", "bank", "zoho_books", "quickbooks", "xero"}


@on("gtm.payment.recorded", "billing.success_share", when=lambda d: int(d.get("amount_minor") or 0) > 0)
async def success_share(ctx: BusContext) -> dict[str, Any] | None:
    s = ctx.services.settings
    if s.success_share_bps <= 0:
        return None
    async with ctx.services.db.tenant(ctx.business_id) as session:
        payment = await session.get(Payment, uuid.UUID(ctx.data["payment_id"]))
        if payment is None or payment.provider in NOT_THROUGH_PLATFORM or payment.status != "succeeded":
            return {"skipped": "not collected through the platform"}
        share = payment.amount_minor * s.success_share_bps // 10_000
        cap = s.success_share_cap_minor.get(payment.currency)
        if cap is not None:
            month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            so_far = await session.scalar(
                select(func.coalesce(func.sum(PlatformCharge.amount_minor), 0)).where(
                    PlatformCharge.kind == "success_share",
                    PlatformCharge.currency == payment.currency,
                    PlatformCharge.created_at >= month_start,
                )
            )
            share = max(0, min(share, cap - int(so_far or 0)))
        charged = await charge(
            session,
            ctx.business_id,
            kind="success_share",
            ref_type="payment",
            ref_id=payment.id,
            cents=share,
            currency=payment.currency,
            note=f"{s.success_share_bps / 100:g}% of a payment collected through the platform",
        )
        return {"charged_minor": share if charged else 0}
