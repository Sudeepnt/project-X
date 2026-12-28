"""Row-level security helpers used by migrations and by the isolation test.

Rule: every table with a ``business_id`` column is protected by RLS (enabled *and* forced, so
the table owner obeys it too) unless it is listed in ``RLS_EXEMPT`` with a reason.
"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import MetaData

# Tables that carry business_id but must be readable without a tenant context.
RLS_EXEMPT: dict[str, str] = {
    "memberships": "listing a user's businesses happens before a tenant is chosen",
    "jobs": "workers claim jobs across tenants, then set the tenant context to run them",
    "routing_keys": "public routes (links, pages, webhooks) resolve the business first",
    "subscriptions": "billing webhooks arrive without a tenant; holds no customer data",
    "usage_counters": "metering is written by system processes; holds counts only",
    "content_fingerprints": "cross-account duplicate checks; holds hashes only, no content",
    "billing_events": "provider webhooks arrive before the business is known; holds ids and types only",
    "desk_queue": "professionals look for work before a business is chosen; holds kind, tier and country only",
    "bench_queue": "operators look for work across their businesses; holds pack, kind, timings and outcomes only",
    "bench_assignments": "which operator looks after which business, read before a business is chosen; ids only",
    "handshake_invites": "the accepting business looks the code up before the two are linked; holds a hash only",
    "village_members": "public cards members chose to publish, read by other members' matching",
    "agent_keys": "public signing keys, published so anyone can verify a mandate; the private half is in the vault",
    "platform_mail_sent": "delivery reports reach the platform before the business is known; a message id and a keyed "
    "hash of the address only",
    "world_reach": "our own people see which businesses an outside item touches; ids and a state only",
}

TENANT_PREDICATE = "business_id = NULLIF(current_setting('app.business_id', true), '')::uuid"


def tenant_tables(metadata: MetaData) -> list[str]:
    return sorted(
        name for name, table in metadata.tables.items() if "business_id" in table.columns and name not in RLS_EXEMPT
    )


def enable_rls_sql(table: str) -> list[str]:
    return [
        f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY',
        f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY',
        f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"',
        f'CREATE POLICY tenant_isolation ON "{table}" USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})',
    ]


def enable_rls_statements(tables: Iterable[str]) -> list[str]:
    statements: list[str] = []
    for table in tables:
        statements.extend(enable_rls_sql(table))
    return statements
