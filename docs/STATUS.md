# Project X: development status by component

As of 2026-12-31. Backend and screens (clients, our employees, outside experts, people without an account). Every row below is built, tested and pushed to
`main`; "Open" lists what code alone cannot settle. The numbers: 1092 backend and 120 web tests, 79 migrations, 84 packs in 9
departments, 12 closed loops, 236 registered event types, 62 registered actions, 111 kinds of object in the ontology,
294 connector entries.

How to read the status: **Built** = every blueprint item for the row has code and tests. **Needs the world** = built,
and the remaining work is something only real customers, a lawyer, a provider or an account can supply.

| # | Component / workstream | Development status |
|---|---|---|
| 1 | Founder Cockpit (Dashboard) | Built, with its screens. Needs the world: WhatsApp and push keys |
| 2 | The Brain (Intelligence, Memory & Learning) | Built. Needs the world: real ledgers to train and test on |
| 3 | Simulation Engine | Built, 8 of 8 steps. Needs the world: a year of real history to prove calibration |
| 4 | Business Twin & Ontology | Built |
| 5 | Closed Loops & Event Ledger | Built |
| 6 | AI CEO, Executives & Departmental Agents | Built (completed 2026-12-07) |
| 7 | GTM, Sales, Marketing & Business Development | Built. Needs the world: platform accounts, ad accounts |
| 8 | Finance, Accounting & Billing | Built. Open: payroll tax tables, real bank feeds |
| 9 | Business Operations & Customer Support | Built |
| 10 | Legal, Contracts & Compliance | Built. Needs the world: a lawyer's review of templates and country rules |
| 11 | Professional Handshake | Built. Needs the world: a lawyer's answer per country, real professionals |
| 12 | Policy Engine, Security & Human Approvals | Built. Open: an independent security review before launch |
| 13 | Connectors & Third-Party Integrations | Built. Needs the world: provider apps registered, real accounts tried |
| 14 | Agentic Village | Built. Needs the world: real members, real deals |
| 15 | Human Help (founder, team, Project X operators; prepaid wallet) | Built (2026-12-16). Needs the world: wallet top-up products in Dodo, real operators |

## What is behind each row

**1. Founder Cockpit.** `/cockpit` (the three numbers, the department briefings, the decisions waiting),
`spine/brain/steer.py` (revenue, profit, churn and the inputs that cause them), the public dashboard, approvals from
the founder's pocket by WhatsApp and web push, the founder's morning brief, and now `/ceo/agenda`. The screen is
`/b/<id>/today`: one page, everything else behind it. Open: WhatsApp and push need their platform keys in settings (without them the app and email
work).

**2. The Brain.** All five parts of blueprint §7: the business as code (the driver tree), rehearsal before action
(forecast-and-check on every proposal, misses traced to the driver), the change detector (lowers autonomy, replans,
tells the founder), memory on three shelves (cases, facts, playbooks), and the scorekeeper (the MORPHEUS score plus
all eight scorecard measures). Learning at three speeds: every action saved as a case, a weekly playbook update for
every pack, and our own small models (`gateway/own_models`). Also: the cost ladder with a verifier on every rung,
the overnight batch queue, the practice company with injected failures, the coordinator, the second-model check, and
prediction model v1. Open: our own models and the prediction model get better only with real approved work.

**3. Simulation Engine.** Finished on 2026-12-07. The eight steps of your brief: drivers with quality scores; at least
10,000 seeded futures; sensitivity and the top three changes; confidence and a plain-words result card; three
default simulations; backtest and calibration; a model that reads the question while code checks and runs it; trend
and seasonality that wait for two full years, plus the change detector shortening the memory. Numbers come only from
code, missing data is said not guessed, and a reworded answer is thrown away if a single figure changed. 81 tests,
including known-answer, same-seed, edge cases and calibration. Decisions I took on your behalf (change any): a
retainer's value is its monthly fee; the memory half-life is 8 weeks, 4 when conditions changed; price elasticity -0.5
and "a salesperson adds one deal a month after three months" are named on the card as guesses, never hidden; the older
`simulation.py` and its `/simulate*` endpoints are kept until you say retire them. Added 2026-12-19: marketing goals
(new subscribers and new leads, counted as the growth goals count them) are scored from the business's own contacts,
also before anything is sold, and plain-words questions about them and about "30% more leads" are understood without
a model. Added 2026-12-20: campaign what-ifs (stop, scale or fund a campaign or channel, measured from the
contacts each brought), with every what-if shown next to carrying on as now. How to run a simulation, call by call:
`docs/SIMULATION.md`.

**4. Business Twin & Ontology.** Completed 2026-12-07; the full ontology of the founder's mandate (step D) added
2026-12-18. The record becomes customers, deals, invoices, people, contracts and deadlines across every department,
joined by `spine/twin/graph.py`: 14 stated effects each tied to the simulation driver it moves, one customer's whole
story across departments, and every deadline from every department in one list with overdue first. The ontology
(`spine/twin/objects.py`, `object_view.py`, `cash_loop.py`): 111 kinds of object with their properties, links (foreign
keys and declared columns, checked against the tables), the action map (every registered action acts on one kind) and
the pack map (every pack names its kinds; tests fail on a gap). The cash loop Client → Deal → Proposal → Contract →
Project → Invoice → Payment is one path, each object recording the one before it (migration 0062). Each object's view
(`/twin/objects/{kind}/{id}`) shows its properties, links both ways, place on the loop, actions, owner and rules for
this business, and its trace. Since 2026-12-31 programs outside can read it with the open-source Ontology SDK
(`spine/ontology/`, `docs/ONTOLOGY.md`): 116 types, links, 16 actions that become cards, 57 functions, and keys. Each
business adds its own kinds of things, details, links and actions on a screen, with versions and one press back (`spine/map/`,
migration 0079); they have lists, boards and pages, and programs see them too. Needs the world: the four ready-made pieces checked
with real companies. Open: records from a spreadsheet, live updates.

**5. Closed Loops & Event Ledger.** Append-only ledger with registered event types and no personal details in it;
row-level security on every tenant table (a test fails if one is missed); 12 loops and 84 packs, each with a verifier
that reads outcomes from records and never from what the agent says it did; stage gates for the seven build stages.
Open: the later stage gates need real customers to pass.

**6. AI CEO, Executives & Departmental Agents.** The blueprint names these only in passing, so I built them to its
coordination rules ("one job per agent, a clear owner for every task"). `spine/executives.py`: a lead for each
department (status, what it owns, its numbers, waiting decisions, open mistakes, risks, whether conditions changed) and
an AI CEO that ranks every signal from every department into a top-five weekly agenda by severity, waiting time and
which of the three numbers it reaches; stored weekly so "carried over for N weeks" is a fact. All code, no model.
Around it: the assistant (plain words to checked actions), the coordinator for ties and deadlocks, the second look.

**7. GTM, Sales, Marketing & BD.** 25 packs covering every row of the blueprint's tables: brand, content and media,
marketing and growth, PR and reputation, sales and business development (lead research, outreach, meeting prep, proposals
and pricing, pipeline hygiene, partnerships). New: cost to win a customer and months to earn it back (`/gtm/economics`),
the measure marketing is graded by, which had no code before. Open: needs connected platform and ad accounts to run live.

**8. Finance, Accounting & Billing.** Double-entry books, quotes to invoices, collections, bills and vendor payments,
bank matching and month-end close, sales tax, credit notes and refunds, usage billing, cash forecast, reports and data
room, investor updates; plan billing and price tests; GST on invoices and invoice PDFs. Open: payroll withholding is a single configurable rate, not tax
tables; bank feeds are built read-only but no real bank has been connected.

**9. Business Operations & Customer Support.** Delivery projects with milestone billing, quality checks, time and margin
per job, contractors, help desk answered only from help articles, onboarding, health score and churn alerts, renewals
and upsell, feedback to the roadmap; product module with website build, release, monitoring and bug fixing.

**10. Legal, Contracts & Compliance.** Clause library and redlines, built-in e-signature with an audit trail,
obligations and renewals, trademarks and IP, privacy and policies; country compliance calendars and country packs, licences, filings with proof, audit bundles; data region fixed per business. Open: templates and country
rules are drafts until a lawyer reviews them.

**11. Professional Handshake.** The blueprint's seven steps (trigger, packet, accept, work, sign-off, hand back, learn)
and its four tiers (self-serve, review, managed, takeover), with a professional's licence number recorded at sign-off and
a rating after. Completed 2026-12-07: staff record per country whether a lawyer confirmed the structure (software
fee from us, professional bills the client, who is liable for what), and the report flags any country serving work
without one. Open: that lawyer's answer, and real professionals.

**12. Policy Engine, Security & Human Approvals.** Plain code, five levels (never, draft, ask first, run and tell, run);
one-way doors (money out, contracts, filings, firing, public statements) can never go above ask-first; step and money
limits per task; two-person approval over a limit; the vault (agents never hold keys, every borrow logged); founder
approvals by WhatsApp or push. Security pass on 2026-12-07 of the public surfaces: every webhook verifies a signature in
constant time and refuses when its secret is missing; Stripe and Standard Webhooks also check a replay window; OAuth
callbacks use single-use state bound to user, business and platform; outbound fetches go through the SSRF guard. One
fix came out of it (a malformed webhook timestamp now refuses instead of crashing). Open: this was my own review, not an
independent one: have one done before public launch.

**13. Connectors & Third-Party Integrations.** 294 catalogued tools: an MCP client with automatic sign-in, an OpenAPI
engine that turns any described API into tools, `api_request` on every keyed or OAuth app, hubs for the rest, custom MCP
or API per founder, own keys or ours; the browser agent as the fallback. Open: no provider has been tried against a real
account; provider apps need registering.

**14. Agentic Village.** Member cards, mandates, market hours, three or more options in random order, structured
offers, agent-to-agent meetings, signed AP2 mandates, referrals and reputation, the partner marketplace. The blueprint's
open question 3 (do deals between agents create real value outside a simulation?) is now measured by
`/open-questions`. Since 2026-12-23 it is a place: a 3D village with a house for every checked business, one face for
clients (`/village`) and one for our own people (`/desk`: the same houses as client businesses, with the work waiting
at each). Open: needs real members.

**15. Human Help.** Agents and people together from day one (`spine/bench/`). Every card that waits for a person,
every approved action that fails ("take over"), every agent request to finalise something, and anything the founder
asks for is a help item. The founder sends it to themselves (the default), a named team member, or a Project X
operator, once or always (standing rules per action type, pack or everything). Every plan includes a number of
operator touches a month (5, 20, 80, 300); after those a prepaid wallet pays. Either is held when the item reaches an
operator, used only when that operator finishes, given back when it's handed back or the founder does it first; with
neither, the work stays with the founder until new ones come or money is added. A named operator and a
backup per business; operators see only the queue until they claim an item, then only that item and its card. Staff
see the scorecard (done, handed back, minutes, accuracy). `/help/minutes` gives the one number: human minutes per
business per month, by who and by pack, with the trend. Open: the top-up products must be created in Dodo
(`PX_DODO_WALLET_PRODUCT_IDS`); the price per touch (25 cents) is a placeholder until you set it.

## Checked this session, beyond the tests

- The real app was started against the real development database, migrations 0052 to 0054 applied, a user and a
  business created over HTTP, and 16 endpoints across the new work answered. (Two of my first guesses at URLs were
  wrong, not the app.)
- That click-through exposed a poor reply: asking about a price change on a business with no sales said "what would you
  change?". It now says there are no won deals to measure a price from. Fixed and tested.
- One flaky test fixed (it depended on a lucky split of random ids; 0 failures in 40 runs, was about 1 in 10).

## What I need from you, in order of value

1. Retire the older `simulation.py`? Or keep both. (Kept for now.)
2. A lawyer's answer per country for the desk, and a review of the legal templates and country rules.
3. Provider apps registered and keys in settings (WhatsApp, push, Stripe, Google, Microsoft, ad platforms), so the first
   real post, payment and message can be tried one at a time.
4. An independent security review before any public launch.
5. Real businesses on it: every "needs the world" above becomes measurable the day there are ledgers.

**The toolbox (2026-12-30).** Outside the 14 components: 78 everyday functions (PDF, pictures, documents,
spreadsheets, text, QR codes, numbers and dates, video, ZIP) on open-source libraries, used the same way by a person,
the AI and our own code (`spine/toolbox/`, `docs/TOOLBOX.md`). Outside files are opened in a separate, limited process.
Programs can call them through the ontology address (`docs/ONTOLOGY.md`). Open: letting outside AI tools call them (MCP).

