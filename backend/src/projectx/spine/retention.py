"""How long each kind of record is kept: the one list, and the one thing that deletes.

A table that only ever grows (rows are written once and never changed: it has no ``updated_at``) must be in
``RULES`` (deleted, or its text blanked, after some days) or in ``KEPT`` with the reason it stays. A test fails when a
new one is in neither, so nothing starts growing forever, or keeping people's data forever, without somebody deciding.

Deletes run in small batches, each its own transaction, so clearing out a big table never holds a long lock. Rows
that belong to a business are cleared by that business's daily cycle, inside its own row-level security; the rest by
``spine.prune``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import text

if TYPE_CHECKING:
    from projectx.services import Services

BATCH = 2000


@dataclass(frozen=True, slots=True)
class Rule:
    table: str
    column: str  # the time that decides: older than `days` goes
    days: int
    why: str
    where: str = ""  # only these rows
    blank: tuple[str, ...] = ()  # empty these columns instead of deleting the row

    def sql(self) -> str:
        """Table and column names come from this file only, never from a request."""
        only = f" AND ({self.where})" if self.where else ""
        if self.blank:
            only += " AND (" + " OR ".join(f"{c} IS NOT NULL" for c in self.blank) + ")"
        # ctid: the row's own address, so one statement serves every table whatever its key looks like
        old = (
            f"SELECT ctid FROM {self.table} WHERE {self.column} < now() - make_interval(days => {self.days}){only} "  # noqa: S608
            f"LIMIT {BATCH}"
        )
        if self.blank:
            sets = ", ".join(f"{c} = NULL" for c in self.blank)
            return f"UPDATE {self.table} SET {sets} WHERE ctid = ANY(ARRAY({old}))"  # noqa: S608
        return f"DELETE FROM {self.table} WHERE ctid = ANY(ARRAY({old}))"  # noqa: S608


# ---- rows of no business, or read before one is known: cleared by spine.prune
PLATFORM: tuple[Rule, ...] = (
    Rule("auth_throttle", "window_start", 2, "counters for sign-in limits"),
    Rule("email_tokens", "expires_at", 7, "one-time links that ran out"),
    Rule("email_tokens", "used_at", 7, "one-time links that were used"),
    Rule("user_sessions", "expires_at", 1, "sign-ins that ran out"),
    Rule("jobs", "finished_at", 14, "work that is done", where="status = 'succeeded'"),
    Rule("jobs", "finished_at", 90, "work that failed for good", where="status = 'dead'"),
    Rule("platform_mail_sent", "sent_at", 30, "matching delivery reports to mail"),
    Rule("handshake_invites", "expires_at", 30, "invitations that ran out"),
    Rule("content_fingerprints", "created_at", 400, "catching the same post on two accounts"),
    Rule("world_items", "seen_at", 400, "outside news; what a business was told is kept in its own record"),
    Rule("world_searches", "wanted_at", 60, "words nobody looks for any more"),
    Rule("world_figures", "wanted_at", 400, "rates and price rises nobody needs any more"),
    Rule("tool_use", "day", 400, "how the built-in tools ran, as counts"),
)

# ---- rows of one business: cleared by its daily cycle
BUSINESS: tuple[Rule, ...] = (
    Rule("model_cache", "expires_at", 1, "answers kept to save asking twice"),
    Rule("tool_runs", "created_at", 30, "what the built-in tools did; the files themselves go after a week"),
    Rule(
        "model_calls",
        "created_at",
        400,
        "what a model was told and said; the cost stays",
        blank=("prompt", "response"),
    ),
    Rule("notifications", "created_at", 400, "old notices"),
    Rule("map_records", "removed_at", 30, "own things somebody took away; until then they can be put back"),
    Rule("sdk_keys", "expires_at", 90, "keys for programs that ran out; making and taking back stays in the record"),
    Rule("product_monitor_checks", "checked_at", 120, "is-it-up checks; incidents are kept in the register"),
    Rule("gtm_page_events", "occurred_at", 760, "views and sign-ups of landing pages; the totals are on the page"),
    Rule("gtm_link_clicks", "clicked_at", 760, "single clicks; the total is on the link"),
    Rule("gtm_post_metric_snapshots", "captured_at", 760, "how a post's numbers grew"),
    Rule("product_events", "occurred_at", 760, "what a client's users did in their product"),
    Rule("vault_access_log", "at", 760, "who read a stored key"),
    Rule("calendar_busy", "ends_at", 90, "busy times read from connected calendars"),
)

RULES = PLATFORM + BUSINESS

# Tables whose rows are written once and stay, with the reason.
KEPT: dict[str, str] = {
    "assistant_turns": "the founder's own conversation; they can read back",
    "bench_assignments": "current state: who looks after which business",
    "bench_queue": "paid work of operators: counts and times only",
    "benchmark_contributions": "anonymous weekly figures; withdrawn at once when a business stops sharing",
    "billing_events": "proof that a payment notice was handled once",
    "consents": "proof of who agreed to what: privacy law asks for it",
    "contact_stage_changes": "history of a contact, without personal data",
    "context_entries": "what the assistant was told to remember; the founder edits it",
    "department_handoffs": "history of work passed between departments",
    "desk_queue": "current state: what professionals may take",
    "fin_accounts": "the books",
    "fin_journal": "the books",
    "fin_journal_lines": "the books",
    "fin_room_views": "who opened the data room: part of the record of a deal",
    "fin_usage_records": "what a customer was charged for",
    "founder_activity": "one small row a day: hours spent",
    "gtm_ad_metrics_daily": "one small row a day: money spent",
    "gtm_assets": "the business's own files; it deletes them",
    "gtm_community_daily": "one small row a day",
    "gtm_data_requests": "proof that a privacy request was answered",
    "gtm_experiment_variants": "part of an experiment",
    "gtm_landing_variants": "part of a page",
    "gtm_links": "links out in the world must keep working",
    "gtm_messages": "messages sent to a customer; blanked when the person asks",
    "gtm_promo_codes": "codes customers hold",
    "gtm_reports": "the business's own reports",
    "gtm_restrictions": "rules the founder set",
    "help_wallet_entries": "money",
    "ledger_events": "the record of everything; never changed or deleted",
    "ledger_heads": "the end of that record",
    "legal_obligations": "part of a contract",
    "mail_messages": "the business's mail; automated mail is deleted by spine.mail.prune",
    "memory_cases": "lessons the business learned",
    "people_acknowledgements": "proof that a policy was read",
    "people_payslips": "employment records the law asks to keep",
    "platform_facts": "our own settings",
    "product_feedback": "links between a ticket and a request, no text",
    "product_site_counts": "one small row a day; deleted by the living website's daily job",
    "product_site_visitors": "deleted by the living website's daily job after the days the business chose",
    "routing_keys": "public addresses must keep working",
    "touches": "how a customer was won",
    "strategy_opinion_runs": "a few a week at most: when the simulation looked and what set it off",
    "trace_export_cursors": "one row a business",
    "usage_counters": "what a plan was used for",
    "vault_keys": "needed to read what they locked",
    "village_deal_states": "proof of a signed deal",
    "village_messages": "messages between two businesses about a deal",
}


async def prune_platform(services: Services) -> dict[str, int]:
    done: dict[str, int] = {}
    for rule in PLATFORM:
        while True:
            async with services.db.session() as session:
                n = int(getattr(await session.execute(text(rule.sql())), "rowcount", 0) or 0)
            done[rule.table] = done.get(rule.table, 0) + n
            if n < BATCH:
                break
    return {k: v for k, v in done.items() if v}


async def prune_business(services: Services, business_id: uuid.UUID) -> dict[str, int]:
    done: dict[str, int] = {}
    for rule in BUSINESS:
        while True:
            async with services.db.tenant(business_id) as session:
                n = int(getattr(await session.execute(text(rule.sql())), "rowcount", 0) or 0)
            done[rule.table] = done.get(rule.table, 0) + n
            if n < BATCH:
                break
    return {k: v for k, v in done.items() if v}
