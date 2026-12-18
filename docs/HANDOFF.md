# RESUME HERE: the handoff for every session, local or cloud

Updated 2026-12-18. This file is the single place that says where the work stands and what comes next. Read it first,
then check it against `git log` and the code. At the end of every session, update it (state, next steps, what the
owner must be told) and add the day's entry to the status log in `docs/PLAN.md`. `docs/STATUS.md` holds the
14-component table with evidence; update it when a component changes.

## The owner's rules (they have been explicit about each)

1. **Backend only.** Never build, suggest or list UI or screens. The owner builds the UI elsewhere. `web/` exists from
   an earlier milestone; leave it alone unless the owner asks.
2. **Work without stopping to ask** mid-task. Pick the sensible default, write it under "Decided by default" below, and
   go on. Only a decision that truly belongs to the owner waits, listed under "Waiting on the owner".
3. **Never commit red.** Tests with every change, small focused commits, push to `main`. In a cloud session, if a push
   to `main` is refused, push the session's branch, open a pull request to `main`, and say so.
4. Open models for everyday work; Claude only for hard jobs (`hard=True`, `PX_LLM_HARD`).
5. Memory lives in our own database, never with a model provider.
6. Every outside tool: the founder adds their own keys, or uses ours.
7. Every need has a free default way (`spine/ways.py`); a paid way only after the founder confirms the cost; never
   upsell.
8. The repository is **public**: no secrets, no personal names or addresses, no machine paths, and not the text of
   the owner's source documents (their technical content is summarised below).
9. The nine design laws in `CLAUDE.md` govern the released product, not the build: never trim a feature because of
   them.

## The source: what Project X is and how it is built

Project X is "the BPO of the agentic era": agents do the work of running a small business; a paid bench of operators
and licensed experts approves, corrects and takes over at gates agreed before go-live. First customers: one-to-five
person digital and service firms. The founder's only job is judgement. The goal in one line: like a personal
assistant that understands intent, remembers, stays on and reminds people, but for businesses, with departments that
run with little to no human help, many founders on one platform.

Phases: agents (phase 1) and the human lane (phase 2) are **one phase** and ship together. Phase 3 (on-site work) is
ignored.

**Build order (layers):** 1 ontology and traces · 2 trust layer · 3 activation contract · 4 integrations · 5 model
router and tests · 6 cash-loop packs · 7 bench console · 8 cockpit (backend for it) · 9 own models.

**Every pack, every time:** Trigger → Agent → Self-check (rules and tests) → Gate → Human if needed → Act → Record →
Learn. Every step writes to the ontology and leaves a trace. The gate passes on its own only within limits; over a
limit or a new client goes to a BPO operator (approves or rejects); work that needs a licence goes to a licensed
expert (signs or takes over); a human decision returns to Act. Every correction becomes a test case and training data.

**Eight departments and their packs** (green = the year-one cash loop):
Intelligence (scout sources, fact-check, daily brief, market signals) · Strategy (plans and goals, market watch,
decision log) · Growth (content, outreach, ads ops, brand kit) · Sales (lead intake, **proposals**, **contracts**,
CRM upkeep) · Finance (**invoicing**, **collections**, **books sync**, payroll, tax handoff) · People (hiring,
onboarding, contractors, HR documents) · Compliance (registrations, filing dates, data privacy) · Admin (vendors,
calendar, documents, inbox triage). A new pack starts only after the last one has run clean for 60 days.

**Activation contract** (per business, before go-live; the founder can tighten it any time): a gate rule for every
pack, money limits per action, who escalates to whom, autonomy shadow → approve each → by exception.

**Business ontology** (the shared memory of each business): agents and humans read and write the same objects;
nothing important lives only in chat or email. The cash loop is one path through the graph:
Client → Deal → Proposal → Contract → Project → Invoice → Payment. Every object on it links to: Person, Vendor,
Employee, Expense, Document, Task, Decision, Rule. Each object type carries four things: **properties** (amount, due
date, status, currency), **links** (client, contract, project, payment), **actions** (send, approve, pay, void,
remind), **owner and rules** (agent or human, its SOP and gate). Each business gets its own copy of the graph, and
every new pack must map to existing objects before any agent is built for it.

**Human bench:** BPO operator (runs the queues every day, about 10 businesses each, a named backup) · module
specialist (owns a module's quality; writes and fixes the SOPs) · licensed expert (accountant, lawyer, HR: signs what
the law requires; we never pose as one). Scorecard: accuracy, speed, escalations that were right.

**Trust layer:** data kept apart per business, role permissions, audit log of everything, consent records (India's
DPDP, GDPR), reversible by default.

**Integrations, year one:** Google Workspace, Zoho, QuickBooks, Xero, HubSpot, WhatsApp, Razorpay, PayPal, Stripe.
Browser agents only where no API exists. **Model router:** the cheapest model that passes each task's test; every
pack has a test set before it ships.

**Non-negotiables:** nothing reaches a customer before it has run on the house business; every hour of hand work
leaves an SOP, template, test or code; no new pack until the last one runs clean for 60 days; never "fully
autonomous": humans gate money and clients. **The one number:** human minutes per business per month
(`/help/minutes`).

## Where it stands (2026-12-18)

`main` at `506c801`, 586 backend tests, migrations `0001` to `0061`. CI was green through `0d05bba`; check the run
for `506c801` first (`gh run list --limit 3`, if `gh` works in the session).

Built from the founder's mandate, newest first (details in the `docs/PLAN.md` status log):
- `506c801` How the work is done: steps (SOPs) per pack in three layers (built-in playbook, a module specialist's
  version, the business's own), put in front of every model call of that pack's work by the gateway
  (`gateway._with_house_rules`, `sops.TASK_PACK`); module specialists own departments; operators' notes from hand
  work, scrubbed of names and numbers. `spine/sops.py`, `spine/sops_api.py`, migration 0061.
- `0d05bba` Activation contract, shadow mode (14 days, graded), corrections become tests (`spine/activation/`, 0060).
- `6f2b336` Zoho Books / QuickBooks / Xero kept in step (`finance/accounting.py`, `finance/books_sync.py`, 0059).
- `349540f` Razorpay and PayPal as well as Stripe, without depending on webhooks; refunds, fees, payouts booked.
- `5602968` The business's own mailbox (`spine/mailbox/`).
- `eef5b0c`, `b15c83a` Publishing and pictures.
- 2026-12-16 Human help / the bench (`spine/bench/`, 0055): help items → founder, a team member or a Project X
  operator, once or always; prepaid wallet; operator queue, claim, packet, approve/reject/done/return; scorecard.

Everything in the 41-page blueprint was built before that (see `docs/STATUS.md` and the status log).

## Next, in order

### 1. Mandate step D: the ontology (in progress, nothing written yet)

Today `spine/twin/graph.py` has `ENTITIES` (16 kinds: contact, deal, payment, invoice, bill, subscription,
tax_filing, ticket, project, contract, obligation, employee, compliance_item, licence, event, reminder), `RELATIONS`
(column-based arrows), `EFFECTS` (cause → simulation driver), `customer_story()`, `deadlines()`, and
`/api/v1/b/{id}/twin/ontology`, `/customers/{id}`, `/deadlines` (`spine/twin/api.py`).

To build (a new module, e.g. `spine/twin/objects.py`, used by `graph.ontology()`):
- **Object types** with title, department, model class(es), and `on_cash_loop`. Add the missing ones. Suggested
  tables: client = `contacts`, deal = `deals`, proposal = `gtm_proposals` (`modules/gtm/sales.py:SalesProposal`;
  `fin_quotes` `finance/selling.py:Quote` is the priced quote), contract = `legal_contracts`, project =
  `ops_projects`, invoice = `fin_invoices`, payment = `payments`, vendor = `ops_vendors` (`ops/delivery.py:Vendor`),
  employee = `people_employees`, expense = `people_expense_claims` and `fin_bills`, document = `admin_documents`
  (`legal/admin.py:Document`), task = `ops_tasks`, decision = `decisions`, rule = the business's rules (activation
  `pack_rules`, `help_rules`, `compliance_rules`: decide and write down which). Person = the people at a client
  (today also `contacts`; decide how a person differs from a client and write it down). GTM actions also need kinds
  for posts, campaigns, ad campaigns, messages, reviews, newsletters, landing pages, episodes, goals, brand book.
- **Properties** read from the model's columns (skip `id`, `business_id`, secrets, embeddings); mark money
  (`*_minor` + currency), dates, status, links.
- **Links** from foreign keys plus declared columns. Many `*_id` columns have no foreign key (e.g.
  `gtm_proposals.deal_id`, `fin_quotes.invoice_id`, `ops_purchase_orders.vendor_id`), so declare those.
- **The cash loop must be one path.** Found missing: a contract does not record its proposal, a project does not
  record its contract, an invoice does not record its project, a payment does not record its invoice. Check first how
  each is created today (sales proposal accepted → contract; milestone billing in `modules/ops`; how a payment
  settles an invoice in `modules/finance`), then add the columns (migration 0062) and set them where the next object
  is made from the last. Test: each consecutive pair on the path is linked.
- **Actions:** all 58 registered actions (`spine/policy/actions.py:all_actions()`, after `load_modules()`) map to an
  object kind. Keep one explicit map, action → kind.
- **Packs:** all 82 packs (`spine/packs/registry.py:PACKS`; 36 have no actions of their own) map to the objects they
  work on. One explicit map, pack → kinds. Tests: every registered action and every pack is in the maps, every kind
  named exists, every action of a pack acts on one of the pack's kinds. That test is how "every new pack must map to
  existing objects before any agent is built" is enforced.
- **Owner and rules, per business** (each business gets its own copy of the graph): for each pack on an object, who
  does it (agent or human: activation `rules()` / `terms_view()` mode and who is asked, plus each action's autonomy
  level from `policy.autonomy.get_state`), its SOP (`sops.in_force`), its gate (mode, money limits, new-customer
  rule, licensed expert `pack.handshake`) and the module specialist who owns the department.
- **Trace:** `decisions` and `ledger_events` both have `subject_type` and `subject_id`; an object's trace is the
  rows whose `subject_id` is its id (about 75 subject names are used in the code today).
- **Per-object view** `GET /api/v1/b/{id}/twin/objects/{kind}/{object_id}`: properties with values, links both ways,
  actions (with recent decisions on it), owner and rules, trace. Personal details only in the API answer, never in
  the ledger. Tests for all of it; update `docs/STATUS.md` row 4.

### 2. Small leftovers from step A
- `spine/calendar/service.py` near line 413: `assert outcome.decision_id is not None` would crash if pack
  `spine.calendar` were off or in shadow. Today `spine.*` packs are skipped by the activation gate, but re-check.
- `spine/browser/service.py` sets run status "blocked" only for the "blocked" outcome; handle "shadow".

### 3. Open list
HTTP+SSE MCP transport · payroll tax tables · 49 connected apps without AI actions · the YouTube note in
`platforms.py` is outdated · invoice PDF with legal/GST details · Wise payouts · re-approval when an approved post
is edited · `docs/DEPLOY.md`: redirect URLs (`{BASE}/oauth/mail/{provider}/callback`, `/oauth/apps/callback`) and
webhook notes · books sync: one tax per rate (India IGST vs CGST/SGST) · no per-business purge of stored files ·
bounces of platform-address mail · retire the old `modules/strategy/simulation.py`?

### 4. Live smoke run
Start the API and the worker against the `projectx` database (`PX_DATABASE_URL=postgresql+asyncpg://projectx:projectx@localhost:5433/projectx`,
`uv run projectx migrate`, API on port 8010), with a local SMTP catcher on port 1025 (`PX_SMTP_HOST=127.0.0.1
PX_SMTP_PORT=1025`). Drive it with small httpx scripts: create a business, connect practice channels, draft the brand
book, read `/cockpit`, `/help`, run a cash loop (deal → proposal → contract → invoice → payment). Record what broke.

## Tell the owner (not yet said)
- Without an agreed activation contract every business works as before; agreeing one switches unnamed packs off
  (the protection packs `gtm.safety`, `gtm.learning` and `spine.*` tools stay on). The first contract is the cash loop
  only (`start_small`).
- Nothing has been tried against real Zoho, QuickBooks, Xero, Gmail, Stripe, Razorpay, PayPal or social accounts:
  no keys yet. Gmail scopes need Google's verification. TikTok's docs time out from the build network.
- Xero apps made since 2 Mar 2026 accept only granular scopes (used). QuickBooks formats were written from memory
  (its docs need a login).

## Waiting on the owner
Provider keys (none yet) · Dodo wallet top-up products (`PX_DODO_WALLET_PRODUCT_IDS`) and plan products · the real
price per human touch · real operators · lawyers per country · an independent security review · simulation numbers
(below).

## Decided by default (the owner can change any of these)
Flat 25 cents per touch (`PX_HELP_TOUCH_PRICE_USD_CENTS`), fixed per wallet at each top-up · top-ups 15/20/50 USD ·
routing to the team is free · an empty wallet keeps work with the founder · retainer deal value = the monthly fee ·
forecast half-life 8 weeks (4 when the change detector fires) · simulation guesses: price elasticity -0.5, marketing
0.5 extra deals per 100k a month with diminishing returns, a salesperson ramps over 3 months to 1 deal a month,
customers pay about 1 month after invoice.

## How to run

**Cloud session:** `.claude/settings.json` runs `infra/scripts/cloud-start.sh` at start. It installs uv and the
backend's packages and starts PostgreSQL 18 + pgvector on port 5433 with the non-superuser role `projectx` and the
databases `projectx` and `projectx_test`, and sets `PX_TEST_DATABASE_URL`. Its log is in `/tmp/projectx-start/`. If it
says PostgreSQL 18 could not be installed, it falls back to the newest Postgres with a stand-in `uuidv7()`; CI on
GitHub (PostgreSQL 18) stays the real check.

**Locally (macOS):** `PGPORT=5433 ./infra/scripts/dev-db.sh start`, then
`export PX_TEST_DATABASE_URL=postgresql+asyncpg://projectx:projectx@localhost:5433/projectx_test`.

**Checks** (all must pass before a commit; the full suite takes about 2 minutes):

    infra/scripts/check-backend.sh            # ruff, format check, mypy, pytest; extra args go to pytest

**New migration:** `export PX_DATABASE_URL=$PX_TEST_DATABASE_URL; cd backend; uv run alembic upgrade head;
uv run alembic revision --autogenerate --rev-id 0062 -m "..."; unset PX_DATABASE_URL`. Check it creates only what you
expect, and for every new tenant table add the `enable_rls_statements` loop at the end of `upgrade()` (a test fails
otherwise). A platform-wide table (no `business_id`) gets no RLS but needs test cleanup (see the autouse fixture in
`tests/test_sops.py`).

## Gotchas
- Run pytest with `< /dev/null`.
- The role `projectx` may not create databases; tests use the existing `projectx_test`.
- Tenant tables need RLS; no personal details in ledger events; only registered event types.
- A module whose import registers events must be imported by `load_modules()` (its department's `module.py`), or the
  event is unknown until something imports it lazily.
- Two tests compare the exact set of fields in an answer (`test_human_help` packet, `test_packs_and_loops` parts):
  adding a field means adding it there.
- Known flaky: the practice test in `test_blueprint_gaps` fails about 1 in 10 (random business id); rerun.
- Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` (or the model the session runs on).
