"""Three ways to get anything done, and the free one is always the default.

Every job a business needs (a logo, a website, its books, its tax return…) can be done three ways:
- free:     built into the platform: code, templates and open models. Costs nothing extra, ever.
- advanced: the platform's strongest model works on it (Claude, for the hard jobs). Costs the model time, shown
            as a range before anything starts, and only after the founder says yes to that amount.
- human:    a vetted professional or agency through the desk. They quote; the founder accepts or not.

The rules, in code:
1. The free way is the default for every job, for every business, whatever its plan.
2. Nothing paid starts without the founder confirming its cost. Agents may never pick a paid way themselves.
3. The money style only changes what is suggested ("save": never suggest paid; "balanced": suggest the advanced way
   where it clearly helps; "best": suggest the advanced way). A human is suggested only when the law asks for one.
4. No upsell: paid ways are listed when asked, never pushed in briefings, nudges or cards.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Way = Literal["free", "advanced", "human"]
STYLES = ("save", "balanced", "best")
DEFAULT_STYLE = "save"


@dataclass(frozen=True)
class Option:
    way: Way
    title: str
    what_you_get: str
    cost: str  # in words, honest: "Free", "About $1 to $4 of AI", "Quoted by the agency (often $300 to $3,000)"
    time: str
    start: str  # the call that starts it (paths under /api/v1/b/{business_id})
    cost_usd: tuple[float, float] | None = None  # range when known in advance


@dataclass(frozen=True)
class Job:
    key: str
    title: str
    department: str
    options: tuple[Option, ...]
    advanced_helps: bool = False  # does the advanced way clearly beat the free one?
    law_needs_human: bool = False  # e.g. some filings must be signed by a licensed person
    notes: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def option(self, way: str) -> Option | None:
        return next((o for o in self.options if o.way == way), None)


def _human(what: str, kind: str, typical: str, time: str = "A few days to two weeks") -> Option:
    return Option(
        "human",
        f"{'An' if kind[0] in 'aeiou' else 'A'} {kind} professional does it",
        what,
        f"Quoted by them (typically {typical})",
        time,
        f"POST /desk/requests (kind {kind})",
    )


JOBS: dict[str, Job] = {
    j.key: j
    for j in (
        Job(
            "logo",
            "Logo",
            "brand",
            (
                Option(
                    "free",
                    "Made for you now",
                    "Several clean logos drawn in code from your name and colours (SVG, any size)",
                    "Free",
                    "Seconds",
                    "GET /gtm/logos",
                ),
                Option(
                    "advanced",
                    "Designed by AI",
                    "An original mark drawn by the strongest model, from your brief",
                    "About $0.20 to $1 of AI",
                    "A minute",
                    "POST /gtm/logos/advanced",
                    (0.2, 1.0),
                ),
                _human("An original identity from a designer", "design", "$100 to $2,000"),
            ),
            advanced_helps=True,
        ),
        Job(
            "brand_kit",
            "Brand kit (voice, colours, positioning)",
            "brand",
            (
                Option(
                    "free",
                    "Written for you",
                    "A brand book from your answers, by open models and rules",
                    "Free",
                    "Minutes",
                    "POST /gtm/brand-book/draft",
                ),
                Option(
                    "advanced",
                    "Deeper strategy",
                    "The hard-jobs model works through positioning and audience",
                    "About $0.50 to $2 of AI",
                    "Minutes",
                    "POST /gtm/brand-book/draft (hard)",
                    (0.5, 2.0),
                ),
                _human("A brand strategist workshop", "design", "$500 to $5,000"),
            ),
        ),
        Job(
            "website",
            "Website",
            "product",
            (
                Option(
                    "free",
                    "Pick a theme",
                    "A clean site from your brand: home, services, about, contact, on your own domain",
                    "Free (your domain is yours to buy from any registrar, about $10 to $15 a year)",
                    "Minutes",
                    "POST /product/sites",
                ),
                Option(
                    "advanced",
                    "Built by AI",
                    "Custom sections and layout written by the strongest model, checked before it goes live",
                    "About $1 to $4 of AI, shown before it starts",
                    "A few minutes",
                    "POST /product/sites/{id}/advanced",
                    (1.0, 4.0),
                ),
                Option(
                    "human",
                    "A web agency builds it",
                    "A brief goes to a vetted agency; they quote, you choose",
                    "Quoted by them (typically $300 to $5,000)",
                    "One to four weeks",
                    "POST /product/sites/{id}/agency",
                ),
            ),
            advanced_helps=True,
            notes="Connect any domain you own; we never resell domains or mark them up.",
        ),
        Job(
            "landing_page",
            "Landing page",
            "gtm",
            (
                Option(
                    "free",
                    "From a template",
                    "A sign-up page with tests between versions",
                    "Free",
                    "Minutes",
                    "POST /gtm/landing-pages",
                ),
                _human("A conversion specialist", "web", "$200 to $1,500"),
            ),
        ),
        Job(
            "content",
            "Posts, articles and newsletters",
            "gtm",
            (
                Option(
                    "free",
                    "Written by open models",
                    "Drafts in your voice, checked for brand and claims",
                    "Free within your plan's daily AI",
                    "Minutes",
                    "POST /gtm/campaigns",
                ),
                Option(
                    "advanced",
                    "Written by the strongest model",
                    "Long-form and tricky topics",
                    "About $0.05 to $0.50 a piece",
                    "Minutes",
                    "PATCH /gtm/powers/content",
                    (0.05, 0.5),
                ),
                _human("An editor or writer", "design", "$50 to $500 a piece"),
            ),
        ),
        Job(
            "post_pictures",
            "Pictures and short videos for posts",
            "gtm",
            (
                Option(
                    "free",
                    "Drawn for you with every post",
                    "Cards, carousels, documents and short text videos in your colours, or your own photos",
                    "Free",
                    "Seconds",
                    "POST /gtm/variants/{id}/picture",
                ),
                _human("Photos, illustrations or edited video", "design", "$100 to $2,000"),
            ),
        ),
        Job(
            "getting_paid",
            "Getting paid by customers",
            "finance",
            (
                Option(
                    "free",
                    "By bank transfer or UPI",
                    "Your bank or UPI details on every invoice; what arrives is matched from your bank statement",
                    "Free",
                    "Minutes",
                    "PUT /finance/settings (payment_details)",
                ),
            ),
            notes="Online payment is there too, with your own Razorpay, Stripe or PayPal account: we add nothing, the "
            "provider keeps its own fee from each payment (usually 2 to 4 percent).",
        ),
        Job(
            "email",
            "Reading and answering business email",
            "gtm",
            (
                Option(
                    "free",
                    "Your own mailbox, connected",
                    "New mail is sorted and answers are drafted; customers become tickets. Works with any provider",
                    "Free",
                    "Minutes",
                    "POST /mailboxes",
                ),
            ),
        ),
        Job(
            "ads",
            "Paid ads",
            "gtm",
            (
                Option(
                    "free",
                    "Run by the platform",
                    "Campaigns within your caps; no markup on your ad spend",
                    "Free (you pay the ad platform directly)",
                    "Same day",
                    "POST /gtm/ads/accounts",
                ),
                _human("A performance-marketing agency", "design", "often 10% to 20% of spend"),
            ),
        ),
        Job(
            "legal_pages",
            "Terms, privacy and policies",
            "legal",
            (
                Option(
                    "free",
                    "From templates",
                    "Terms and privacy pages filled with your details",
                    "Free",
                    "Minutes",
                    "PUT /legal/settings",
                ),
                _human("A lawyer reviews or drafts them", "legal", "$100 to $1,500"),
            ),
        ),
        Job(
            "contracts",
            "Contracts",
            "legal",
            (
                Option(
                    "free",
                    "Templates and tracking",
                    "Clause library, obligations and renewals tracked",
                    "Free",
                    "Minutes",
                    "POST /legal/contracts",
                ),
                _human("A lawyer drafts or redlines", "legal", "$100 to $2,000"),
            ),
        ),
        Job(
            "bookkeeping",
            "Bookkeeping",
            "finance",
            (
                Option(
                    "free",
                    "Done by the platform",
                    "Double-entry books, invoices, matching and reports",
                    "Free",
                    "Every day",
                    "GET /finance/reports/pnl",
                ),
                _human("An accountant reviews each month", "accounting", "$50 to $500 a month"),
            ),
            notes="If your accountant works in Zoho Books, QuickBooks or Xero, connect it: invoices, credit notes and "
            "payments are copied there by themselves, and payments they record come back.",
        ),
        Job(
            "tax_filing",
            "Tax returns",
            "finance",
            (
                Option(
                    "free",
                    "Prepared for you, you file",
                    "The return prepared from your books; you review and file it yourself",
                    "Free",
                    "On the due date",
                    "GET /finance/tax",
                ),
                _human("A tax professional reviews and signs", "tax", "$20 to $300 a return"),
            ),
            law_needs_human=False,
            notes="Where your country requires a licensed signature, the desk is suggested.",
        ),
        Job(
            "payroll",
            "Payroll",
            "people",
            (
                Option(
                    "free",
                    "Run by the platform",
                    "Payslips, deductions and payments prepared for approval",
                    "Free",
                    "Every pay day",
                    "GET /people/payroll",
                ),
                _human("A payroll specialist checks each run", "payroll", "$20 to $200 a run"),
            ),
        ),
        Job(
            "support",
            "Customer support",
            "ops",
            (
                Option(
                    "free",
                    "Answered from your help articles",
                    "Common questions answered, the rest passed to you",
                    "Free",
                    "Minutes",
                    "GET /ops/tickets",
                ),
                Option(
                    "advanced",
                    "Harder questions by the strongest model",
                    "Drafts for tricky tickets",
                    "About $0.02 to $0.20 a ticket",
                    "Minutes",
                    "PATCH /gtm/powers/inbox",
                    (0.02, 0.2),
                ),
            ),
        ),
    )
}


def style_of(business: Any) -> str:
    style = ((getattr(business, "settings", None) or {}).get("money") or {}).get("style")
    return style if style in STYLES else DEFAULT_STYLE


def suggested_way(job: Job, style: str) -> Way:
    """What to suggest. Always free unless the founder asked to see better-than-free where it helps."""
    if job.law_needs_human and job.option("human"):
        return "human"
    if style == "best" and job.option("advanced"):
        return "advanced"
    if style == "balanced" and job.advanced_helps and job.option("advanced"):
        return "advanced"
    return "free"


def require_confirmed(way: str, confirm_cost_usd: float | None, estimate: tuple[float, float] | None) -> None:
    """A paid way starts only when the founder confirmed at least the top of the estimate."""
    from projectx.kernel.errors import ValidationFailed

    if way == "free":
        return
    if estimate is None or confirm_cost_usd is None or confirm_cost_usd < estimate[1]:
        top = f"${estimate[1]:.2f}" if estimate else "the quoted amount"
        raise ValidationFailed(
            f"This costs up to {top}. Confirm that amount to go ahead, or use the free way.", code="confirm_cost"
        )


def job_view(job: Job, style: str) -> dict[str, Any]:
    suggest = suggested_way(job, style)
    return {
        "key": job.key,
        "title": job.title,
        "department": job.department,
        "default": "free",
        "suggested": suggest,
        "notes": job.notes,
        "options": [
            {
                "way": o.way,
                "title": o.title,
                "what_you_get": o.what_you_get,
                "cost": o.cost,
                "time": o.time,
                "start": o.start,
                "cost_usd": list(o.cost_usd) if o.cost_usd else None,
                "free": o.way == "free",
                "suggested": o.way == suggest,
            }
            for o in job.options
        ],
    }
