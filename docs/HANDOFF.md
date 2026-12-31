# RESUME HERE: the handoff for every session, local or cloud

Updated 2026-12-31. This file is the single place that says where the work stands and what comes next. Read it first,
then check it against `git log` and the code. At the end of every session, update it (state, next steps, what the
owner must be told) and add the day's entry to the status log in `docs/PLAN.md`. `docs/STATUS.md` holds the
14-component table with evidence; update it when a component changes.

## The owner's rules (they have been explicit about each)

1. **Everything has a screen, and it works.** On 2026-12-25 the owner asked for every part of Project X to have its
   screen, for clients and for our own employees (the BPO side), and for the client side to stay "just a cockpit, most
   of the rest hidden". This replaces the older "backend only" line, which `CLAUDE.md` still carries. A new feature
   comes with its screen: a folder, see `docs/FUTURE.md`. Build so that what the next five years bring is an addition,
   not a rewrite.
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
10. **The focus (the owner, 2026-12-18).** Project X is where a business runs itself: social media, sending email,
   marketing, sales, campaigns, data analytics, the simulation (how to run one), and connecting the business's tools
   together. Work there. Don't spend sessions on the accounting-app sync (Zoho Books, QuickBooks, Xero) or payroll;
   touch them only if the owner asks. Project X has nothing to do with any other project on the machine.
11. **The look (the owner, 2026-12-27).** Panelo UI (github.com/raycanvas-ai/paneloui, MIT) is the base of every
   screen, old and new: use its real parts, already copied into `web/src/components/panelo`. Keep the distances from
   the pictures the owner sent before, and the usual rules for good screens. The rules are in `docs/DESIGN.md`. For
   another wish, change the shared pieces first, then look at every page again.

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

## Where it stands (2026-12-31)

`main` has every part of the product with a screen, on both sides; migrations `0001` to `0079`. Check the latest CI run
first (`gh run list --limit 3`, or `gh api repos/<owner>/<repo>/actions/runs?per_page=3`).

Built from the founder's mandate, newest first (details in the `docs/PLAN.md` status log):
- 2026-12-31 **The map editor: each business's own map, without a developer** (`docs/ONTOLOGY.md`, "The map editor"; the owner:
  "Build the map editor"). A law firm adds Case and Hearing, with details, links, a board and buttons; used the next minute.
  - *Our employees* (Desk, Businesses, a client, "Their map"): the picture, or the same as a list. Add a thing, a detail, a link
    (by form or by drawing it), an action, or a ready-made piece; see what will change and for how many records; publish.
  - *Client*: a notice of each change with the way back; "Your own records" (list, board, one page each); own details and linked
    records on the customer, deal, job and invoice; in search, in "Everything you have" and in the assistant's "find". The
    same editor is under The whole business on one map, How it connects.
  - *Rules*: one draft, numbered versions, one press back; nothing is lost by editing; ours see counts only; what hides records or
    shows more waits for the owner's yes, which nobody of ours can give; own actions can't pay, publish, sign or write out.
  - *Programs* see it through the Ontology SDK, per business and per person (`spine/ontology/own.py`).
  - Code: `spine/map/`, migration 0079, `web/src/components/map/`, `components/own/`, `hubs/own/`. Tests: `test_map.py`,
    `test_sdk_map.py`, `test_sdk_client.py` (the real SDK with an own type), `web/src/__tests__/map.test.tsx`.
  - *Found and fixed on the way*: the list of work for people (`GET /help`, and one item) showed cards about pay to editors.
- 2026-12-31 **The business as objects, for programs** (`docs/ONTOLOGY.md`; the owner asked for the open-source Ontology SDK at
  the core). That SDK is only the client half, so this is the server half: `@osdk/client` 2.107.0 works against us unchanged.
  - 116 object types with properties and links both ways, made from `spine/twin/objects.py`; filters, sorting, pages, counts and
    sums; 16 actions through the same functions as our buttons; 57 toolbox functions. What isn't supported is refused.
  - *Screen*: Tools and extras, "Your own programs": make a key, see when it was last used, take it back.
  - *Who sees what*: `spine/twin/rows.py` (rows) and `Sight` in `spine/ontology/schema.py` (types, properties, links).
  - *Found and fixed on the way, in the Twin's own pages*: introductions between other businesses could be listed by anyone,
    a job offer's card could be read by an editor, and who has access to what was not kept for admins.
  - Code: `spine/ontology/`, migration 0078 (`sdk_keys`), `web/src/hubs/extras/programs.tsx`. Tests: `test_sdk.py`, and
    `test_sdk_client.py` with the real SDK (needs `npm ci` in `backend/tests/sdk`; CI does it).
- 2026-12-30 **The toolbox: 78 everyday tools, built in** (`docs/TOOLBOX.md`; the owner: "a page … PDF to another,
  conversion, these kind of tools … don't write this from scratch … our AI can just quickly access them … instead of
  AI doing it, it has to access the function"). One list of functions serves a person, the AI and our own code.
  - *Client* (`/b/<id>/toolbox`): find a tool by what you need, drop the files, set the few options, take the result,
    or hand it to the next tool. "What was made" keeps each result a week, by people and by the AI.
  - *Our employees* (`/desk/toolbox`): the same tools (nothing kept), how each ran across every business as counts
    and times, what the server is missing, and what each tool is built on.
  - *The AI*: every function as a name, a description and a JSON Schema (`/toolbox/functions`); the assistant has a
    `use_tool` step for sums, dates, units and QR codes; a PDF or Word file in Google Drive is read by `doc.to_text`.
  - Built on pypdf, Google's PDFium, Microsoft's MarkItDown, LibreOffice, Pillow, FFmpeg, Tesseract and others; four
    of them are Rust (oxipng, resvg, VTracer, calamine). Each licence is named and checked by a test.
  - A file from outside is opened in a process of its own: no keys, no database, limits, and no network where the
    machine allows that. The engine behind a function can be swapped (Rust, anything) without its callers changing.
- 2026-12-28 **Checks by our people are in every plan** (the owner's yes), so "Send to Project X team" works from the first
  day: Free 5, Autopilot 20, Growth 80, Scale 300 a month, used before the help balance.
  - Code: `spine/bench/wallet.py` (`means`, `hold`, `give_back`, `more_now`), `checks_per_month` in `spine/billing/plans.py`,
    `help_items.included_in` (migration 0076), `web/src/lib/checks.ts`. Tests: `backend/tests/test_included_checks.py`. Tests of
    the balance itself use the fixture `pays_per_check`.
- 2026-12-28 **The three choices right there, one press each** (the owner: "it has to be right there", "make sure founder
  gets to click as less as possible"). Review, send to our team, always send: on every row, card, notice and answer that
  waits, in every section. No dialog, no tick box; the price is beside them and "Undo" follows. "Send all" and "Always send
  everything" stand above Waiting, Home and People who help. With the keyboard the place moves on to the next card.
  - Code: `web/src/components/review.tsx` (`CardHere`, `HandHere`, `SendWays`, `SendAll`), `web/src/lib/cards.ts` (many cards in one
    question), `spine/bench/review.py` (`send`, `send_all`, `take_back`, `terms`), `GET /decisions?ids=`, `/decisions/{terms,send,take-back}`.
- 2026-12-28 **Live: who is doing what right now** (`docs/LIVE.md`; the owner: "mainly I need … look and feel, you know what's
  happening with departments, what's happening in other agents", and for a client what our employees are doing).
  - *Client* (Live, a fixed place in the menu; Home, "What everyone is doing"): the chart of everyone, a moving board per
    department, the real work in small windows, one yes for several plain cards, and the Project X people at work for them.
  - *Our employees* (Desk, Live): each of us and on what, every client and what its agents did last; one client's boards.
  - *Both*: "Today", the day by the hour: a line for meetings, each department or agent, and each person, with what is over,
    under way, asked for and planned. The desk has it for our own people and for one client.
  - *Home at one glance*: the next meeting, counts to press, and the first waiting card open with its words and its yes. The
    yes button names what happens ("Approve and send"), from the action itself (`yes` in `spine/policy/actions.py`).
  - Code: `spine/floor/`, `modules/*/at_work.py`, `web/src/cockpit/First.tsx`, `web/src/components/floor/`, `web/src/hubs/live`, `web/src/deskhubs/floor`.
- 2026-12-28 **Support, in both directions** (the owner: "a section for support tickets or solving customers' or clients'
  queries").
  - *Client* (Support): questions as conversations, help articles, how it's going, set-up; the three ways to answer. One
    line on Home when customers wait. "Contact Project X" (the person's menu) is where they ask us, free.
  - *Their customer*: `/help/<business>` (articles, search, ask) and `/ticket/<link>` (read, write back, rate).
  - *Our employees* (Desk, Support): clients who ask us, with a private note and who has it; whose customers wait, in
    numbers only. A customer's question that was sent to us opens on the round as its conversation with a box to answer.
  - Code: `modules/ops/{conversation,support,support_public}.py`, `spine/support/`, `web/src/hubs/{support,ask-us}`,
    `web/src/deskhubs/support`, `web/src/publicpages/{help,ticket}`, `web/src/components/chat.tsx`.
- 2026-12-28 **The simulation reads every department, and the world outside** (`docs/SIMULATION.md`; the owner: "if we
  don't tell them they will never know"). When something is released that does what a client sells, they are told what it
  is, how much of their own money it touches, what they could lose, and what to charge instead.
  - *Client* (What if): "World outside" (each item with the figures, lower the price as a test or after a yes, keep an eye
    on it, not about us, what is watched) and "What it knows" (every department and how fresh it is). The strongest one
    is the first opinion on Home.
  - *Our employees* (Desk, World outside): check, leave out or add an item, and see where we look and what is broken.
    "Ask the simulation" also shows the client's list and what the simulation knows about them.
  - A run now also starts from what is on its way: open deals, bills, tax, pay, people joining or leaving, price rises.
- 2026-12-28 **Three ways to review** (the owner's words: review it, send it to our employees, always send it to
  them). Every card that waits for a yes has the three: *Review* · *Send to Project X team* · *Always send* (this kind, and
  the ones that wait now). `spine/bench/review.py`, `web/src/components/review.tsx`; it is the human help that was there.
  - *Client*: a card that went over leaves every count, reminder and "waiting for you" list, and shows under "With
    Project X" with who has it, "Take it back" and "Review this kind myself from now on". The same line is on a post,
    a calendar invitation, a review's answer and a message in the inbox. "Who reviews what" is one list of every kind.
    They hear the answer (and whether our person changed the words); one handed back returns with the reason.
  - *Our employees* (Desk, Round): they see the whole card, with the real words per platform and the pictures, can
    change them, then approve, reject or hand back. What is due first is first; due within the hour is marked, and
    everyone on the desk may take it.
- 2026-12-27 **Panelo UI under every screen** (`docs/DESIGN.md`): the owner chose it as our base. Its real code is in
  `web/src/components/panelo` with its licence; buttons, fields, menus, dialogs, tabs, tables and charts are built on it
  and the earlier library (Radix) is gone. The frame is now a menu on a grey ground with the page as one rounded sheet.
  Rebuilt on its pages with our own numbers: Home, Analytics (against the days before), Sales (the pipeline strip),
  Posts (the week), Inbox (list, conversation, who it is), Audience, Waiting for you, Sign in. No made-up figures.
- 2026-12-27 **A new look for everything** (the colours and the frame are now Panelo's, see above): warm paper, white sheets, ink for the words and the one
  main button, colour only for state and charts, a floating side panel. It covers the client side, our employees' desk,
  sign-in and first run, the village on both sides, the pages people without an account open, and the pages and emails
  the server makes. One panel for both faces (`web/src/components/layout/side.tsx`): search and "Ask anything" for a
  client, "Take the next one" for our people, pinned areas, the open area with its tabs as a tree, the person at the
  foot; it folds, and is a bar or a drawer on a phone. Light, dark, or the same as the device. A dead link is now a page
  with words instead of bare text or code. Checked: all 160 client pages in light, dark and on a phone, the 13 desk
  pages, sign-in, the outside pages, and the main sheets, menus and dialogs, for contrast, names, order and target size, and for anything cut off at the edge.
- 2026-12-27 **Social media posts, start to finish**, on both sides (`docs/POSTS.md`):
  - *Client* (Posts, `/b/<id>/content`): write your own words (posted exactly as written) or let AI write; your own
    picture or video, or one we draw; see how it looks on each platform; say yes or no right there; change the time,
    post now, stop, try again, take down, or post by hand. A calendar that reads as a list of days on a phone.
  - *Accounts* (Channels): Bluesky can be connected; which account posts go to when there are several; what is open and
    what isn't, said plainly.
  - *Our employees* (Desk, Posts): every business they look after, those that need something first; send a failed post
    again, or remind the client. Staff also see what each platform still needs from us. Never a post's words.
  - Bugs found and fixed on the way: moving a post's time did not move it; putting a post away did not stop it; with
    several accounts on a platform, posts could go to the wrong one (or to a practice one).
- 2026-12-26 **Everything has a screen.** Four faces, all in `web/`:
  - *Client* (`/b/<id>/today`): a cockpit with an ask box, four numbers, what waits for a yes and what the simulation
    thinks; every other area sits behind "Everything" and search. Areas are folders in `web/src/hubs/`: sales, your
    name out there, website, product, work, people, money, books, legal, office, calendar, plan and progress, what-if,
    business map, AI team, experts, tools and extras, ask; older pages are in `legacy.ts`.
  - *Our employees* (`/desk`): the round, how work is done, team, businesses, ask the simulation, licences, prices,
    health, the company, our models, partners' skills (`web/src/deskhubs/`).
  - *Outside experts* (`/desk/cases`): join, cases, sign; staff check, turn down or stop them; mail at each step.
  - *People without an account* (`web/src/publicpages/`): a quote, a contract to sign, a paid page, an event, the
    data room, a policy, a card, permission to act, selling a skill.
- 2026-12-26 **The living website** (`docs/LIVE-SITE.md`): a client's site remembers a visitor who agrees, puts what
  they looked at first, says welcome back, and asks them to take the service; one visitor in ten sees the plain site so
  the gain is measured. A client makes the first site by saying what they do and what they sell.
- 2026-12-26 **The simulation gives its opinion by itself** every day, and checks later whether it was right. Anyone in
  the business, or our employee looking after it, can ask in plain words. What the records can't say, the person can
  guess ("10% more leads") and see where that leads.
- 2026-12-24 More screens on both sides. Clients: **Tools** (`/b/<id>/tools`): the 294 connectable apps, connect by
  one click, a key, an MCP address or an API description, how far the AI may go in each, disconnect. Employees: the
  desk now has three parts: **Round** (the 3D map), **How work is done** (`/desk/how`: a specialist's steps per kind
  of work, what went wrong, notes from hand work, publish a new version) and **Team** (`/desk/team`, staff: add
  someone by their sign-in email, capacity, away, the departments they write steps for, the scorecard).
- 2026-12-23 The village in 3D, with two faces (`web/src/village/`). Clients: `/b/<id>/village`, a house for every
  checked business, search and shortlist, deal rooms, introductions, their own card and their agent's limits.
  Employees: `/desk`, the same village as a round of client businesses with lanterns where work waits; they take work,
  approve, finish or hand back; staff also check new members, settle disputes, name who looks after whom and see the
  team. Two more parts got their screens on the client side: "People who help" (human help and its wallet) and
  "What if" (the simulation). `projectx seed-village` fills a practice village (development only).
  `projectx seed-data-client` adds a client who sells data, with a new tool out against it (development only).
  `projectx seed-support` adds customers' questions and clients asking us to that village (development only).
- 2026-12-20 Campaign what-ifs: each campaign's and channel's share of new contacts (and a paid campaign's cost per
  lead) measured from the contacts it brought; stop, scale or put money into one, in settings or plain words; every
  what-if shown next to carrying on as now.
- 2026-12-19 Simulation: marketing goals (new subscribers, new leads) are scored from the business's own contacts,
  also before anything is sold; a live run on the demo company fixed three things a person would trip on. How to
  run one: `docs/SIMULATION.md`.
- 2026-12-18 After step D: GST on invoices (0064); invoice PDFs, kept as sent and attached to the email; bounces of
  mail sent from the platform's address (0065); MCP servers on the older HTTP+SSE transport; the live smoke run
  (`infra/scripts/smoke.sh`), which found and fixed an invoice PDF bug; Google checked against Google's own API
  descriptions, and Google Chat, Meet and Workspace admin connected directly; bounce webhooks of Resend, Postmark,
  SendGrid and Mailgun (0066).
- 2026-12-18 Step D, the business ontology:
  - **The cash loop is one path** (migration 0062): `legal_contracts.proposal_id`, `ops_projects.contract_id`,
    `fin_invoices.project_id`, `payments.invoice_id`, filled in for earlier records too. `spine/twin/cash_loop.py`
    `tie(session, deal_id)` fills a deal's empty links under a per-deal advisory lock; it is called wherever a
    proposal, contract, project or invoice is made (`write_proposal`, `draft_contract`, `upload_contract`,
    `start_project`, `create_invoice`); `apply_payment` records the first invoice a payment settled. Milestone invoices
    name their project and deal.
  - **Object types** `spine/twin/objects.py`: `TYPES` (111 kinds: department, tables, `on_cash_loop`), properties read
    from columns (money/date/status/link marked; `id`, `business_id`, secrets, hashes, search vectors hidden), `links()`
    (foreign keys + `DECLARED` columns; a contact is a client on the money side, a person elsewhere), `ACTION_KIND`
    (every registered action → one kind), `PACK_KINDS` (every pack → its kinds). `tests/test_ontology.py` fails when a
    new action or pack is not mapped, names a kind that doesn't exist, or a pack's action acts outside its kinds: that
    is how "every new pack must map to existing objects before any agent is built" is enforced.
  - **One object whole** `spine/twin/object_view.py`, `GET /api/v1/b/{id}/twin/objects/{kind}/{object_id}`: properties
    with values, links out and in (newest 10 per link), its step on the cash loop with the object before and after,
    actions on it (level earned, one-way door, money, recent decisions), owner and rules per pack (who does it: from
    the activation contract when one is agreed, else from each action's level; its steps in force; its gate; the
    licensed expert; the department's specialists), and its trace (ledger events and decisions whose subject is its
    id; new indexes on `subject_id`). `GET /twin/objects` is the whole map; `/twin/ontology` now includes it.
    Old kind names (`contact`, `bill`, `event`, used by `/twin/deadlines`) open as `person`, `expense`, `meeting`.
  - Fixed on the way: job margins left milestone revenue out; the worker never loaded `spine/apps/actions.py`, so an
    approved write to a connected app had no executor there; the cloud start script never started Postgres (the
    `postgres` user could not write its log) and now takes `PX_PG_PORT`.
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

### 1. Mandate step D follow-ups (small)
- A new pack or action: add it to `PACK_KINDS` / `ACTION_KIND` in `spine/twin/objects.py` (the test says which).
  A new table that is an object: add it to `TYPES`; a new `*_id` column without a foreign key: add it to `DECLARED`.
- Incoming links on a much-linked object (a client) run one small query per linking column (about 40). The smoke run
  answered a client's whole view in 84 to 127 ms, so no indexes were added; look again with real volumes.

### 1b. The ontology, next stages (`docs/ONTOLOGY.md`, "What comes next")
A spreadsheet brought into an own thing, with what doesn't fit said row by row · the ready-made pieces corrected with three
real companies · live updates · the same map for outside AI tools (MCP) · details worked out from others.

### 2. Open list (each waits on something code alone can't settle)
- **46 connected apps without AI actions of their own**: 42 reached only through a hub (Zapier, Make, Pipedream, n8n)
  or the browser agent, 2 by a pasted MCP address (Zapier, Pipedream), 2 "custom". Giving one its own API means
  checking that provider's current docs, which the cloud network mostly can't reach (list them with
  `[a.key for a in catalog.APPS.values() if not a.api and not a.mcp_url]` in `spine/apps/catalog.py`). Google's can:
  `https://{api}.googleapis.com/$discovery/rest?version=...` is the published description of every Google API (its
  paths, fields and scopes), so check Google work against it. Google Business Profile (access needs Google's
  approval), Google Cloud and Firebase (only broad scopes) stay with the hubs. Elsewhere, a provider's own library on
  npm or PyPI (both reachable) often carries its formats, and sometimes signed test data: the bounce webhooks were
  built that way.
- **Wise payouts**: Wise's API docs can't be reached from here either.
- **Retire the old `modules/strategy/simulation.py`?** The owner's call (`docs/STATUS.md`).

### 3. Live smoke run (done 2026-12-18; run it again after big changes)
`PX_PG_PORT=5434 infra/scripts/smoke.sh` (port as the database runs): API on 8010 and the worker against the
`projectx` database, a mail catcher on 1025, and `infra/smoke/run.py` driving a new business by HTTP only through
practice channels, brand book, cockpit, help, and the cash loop with GST, the PDF in the email, payment and balanced
books. All 38 steps pass. Add a step for each new flow.

## Tell the owner (not yet said)

- The map editor's ready-made pieces (Project work, Monthly work, Client people, Cases) are our own reasoning from the research.
  Sit with a real law firm and a real studio, and correct them there: that is what the editor is for.
- An own action marked "ask for a yes" shows only to people who see the whole business; a member let into one department can ask
  but doesn't see the card.
- The toolbox needs three programs on the server: LibreOffice, FFmpeg and Tesseract. The Docker image now installs
  them, which makes it larger (LibreOffice is the big one). Without one, its tools show as "Not set up here yet".
- Tesseract reads English out of the box. Hindi and other languages are one small package each
  (`tesseract-ocr-hin`), added to the Dockerfile when wanted.
- The three faults found in social posts (written a day ahead, a "no" ends the post, "This takes a moment") and the
  double invoice from the research report are still open. Nothing was changed there.
- The outside sources were tried live on 2026-12-28. Hacker News, GitHub's search, the World Bank and the European Central
  Bank answer and are read rightly. World news (GDELT) refused: first "slow down", at the pace it asks for, then every
  connection was dropped. It may only dislike the address of a cloud machine, so look at Desk, World outside, "Where we
  look" on the first day on a real server. **Until it answers, business news is thin**: Hacker News is mostly tools for
  programmers (of 519 products in a month, about 14 do work a small firm sells).
- The currencies the European Central Bank does not list (the dirham, the riyal) have no rate, so amounts in them are left
  out of the numbers, as the screen says.
- Every request the product sends to an outside service names it and this repository (`User-Agent` in `services.py`). Change
  it to the product's own address before launch.
- Local trades (a new shop in town) are hardly covered at all. A paid news service can be added as one more source if the
  owner agrees to its cost.
- "Send to Project X team" works for a real client from the first day: every plan includes checks by our people each month.
  What goes beyond them comes from the help balance, and adding money isn't switched on (the Dodo products are missing).
  Until then what is over waits for next month's checks, or staff add credit by hand on the desk's client page.
- The new look was checked in one browser (Chromium) with practice data. Safari on an iPhone and a screen reader have
  not been tried.
- Posting has never been tried with a real account. Bluesky, Telegram and Discord need only the client's own key and
  can be tried first. Facebook, Instagram, Threads, TikTok, YouTube, LinkedIn, X and Pinterest need our own app at each
  of them, a public https address, and most of them a review; Desk, Posts, Platforms lists exactly what is missing.
- Partners who sell a skill see what they earned, and we see what we owe them (desk, "Skills from partners"). The money
  itself is sent by hand and then marked as paid; automatic payouts need a payments account that can pay people.
- Not tried for real, because it needs accounts or a server: payments, real posting, a real AI model, a client's own
  web address, installing on a phone, WhatsApp. Everything was walked through with practice accounts in a browser.
- The living website speaks English only. Review sites have no way in, so an answer to a review is pasted by hand.
- `CLAUDE.md` still says "backend only"; it is the owner's file, so it was left. Rule 1 above is the current one.
- Step D is built: every object of a business, its links, actions, owner and rules, and trace, in one graph; the cash
  loop is one path from client to payment. Two bugs found on the way are fixed (job margins without milestone
  revenue; connected-app writes the worker could not carry out). Cloud sessions now get their database.
- Without an agreed activation contract every business works as before; agreeing one switches unnamed packs off
  (the protection packs `gtm.safety`, `gtm.learning` and `spine.*` tools stay on). The first contract is the cash loop
  only (`start_small`).
- A post now goes out only with the exact words (and pictures) a person approved; an edit after approval asks again.
- There is no way to delete a business yet. Its files can now be removed (`projectx purge-files <id>`, only once the
  business is no longer active), but its records need a decision first: books must be kept for years, and the ledger
  is append-only by design.
- Nothing has been tried against real Zoho, QuickBooks, Xero, Gmail, Stripe, Razorpay, PayPal or social accounts:
  no keys yet. Gmail scopes need Google's verification. TikTok's docs time out from the build network.
- Invoices in India now carry the place of supply and CGST + SGST or IGST, and the books app gets the matching tax
  (a GST group within the state, an IGST tax between states). Zoho Books' India fields (`place_of_supply`,
  `gst_treatment`, `gst_no`) and the `gst_treatment` values sent (`business_gst`, `consumer`, `overseas`) match
  Zoho's OpenAPI documents as carried by a package generated from them (`effect-zoho` 0.2.0 on npm, not Zoho's own);
  the form of an Indian place of supply (a two-letter state code) isn't stated there and is still from memory.
- Mail that a business sends from the platform's address can now learn that an address is dead, once the install
  has a bounce mailbox (`PX_BOUNCE_*` in `docs/DEPLOY.md`) or, for Resend, Postmark, SendGrid and Mailgun, their
  bounce webhook and its secret. None of them has been tried with a real account.
- The first live run (API, worker, real database, a mail catcher) went through the whole cash loop. It found one bug,
  now fixed: an Indian business that hadn't given its GSTIN sent a PDF titled "Tax invoice" with "Place of supply:
  Outside India"; it is now a plain invoice, and the approval card says the GSTIN is missing.
- With no mailbox connected and no reply-to address set, a customer's answer to mail from the platform's address goes
  to that no-reply address. Onboarding should ask for one (or connect the mailbox).
- Every invoice now goes out with its PDF attached (a tax invoice in India), and the same copy can be downloaded later.
- The village opens to anyone for now (`PX_VILLAGE_OPEN_MIN_MEMBERS=0`). The plan was to keep it shut until about 50
  businesses have joined; set it before launch, or early members walk into an empty place.
- Making someone an employee is now a screen: Team on the desk, "Add someone", by the email they signed up with.
  Then "People" on a house in the map says who looks after which business. Someone must be made staff by hand first
  (`users.is_staff`): there is deliberately no screen that grants that.
- One-click connecting of a tool (Slack, Notion, HubSpot and the rest) needs the platform's own sign-in app with each
  provider (`PX_OAUTH_CLIENT_IDS`). Until then the Tools screen offers "use your own app" with the return address.
- Campaign what-ifs: "what if we stop the Instagram campaign / double the newsletter campaign / put 20,000 more a
  month into it?" now gets an answer from the business's own records, next to carrying on as now ("new contacts about
  17 instead of 224"). A campaign that hasn't run gets no made-up number.
- The simulation now gives the odds of a marketing goal (new subscribers or new leads), from the business's own
  contacts and before it has sold anything, and what would move it most (more new leads). How to run a simulation,
  call by call: `docs/SIMULATION.md`.
- Google Chat, Google Meet (what was said, where a transcript was made) and the Workspace directory now connect with
  one Google sign-in and are read only. YouTube uploads share one Google project for the whole platform: by default
  100 a day (Google's figure), so more must be asked of Google before launch.
- Xero apps made since 2 Mar 2026 accept only granular scopes (used). QuickBooks' formats, once written from memory,
  now match Intuit's own SDK (Java, 6.7.0 on Maven Central): every field and value the sync writes and reads, the
  address, minor version 75 and `requestid`. One difference is left as it is: the SDK voids with `include=void`, the
  sync with `operation=void` (the API reference's form for an invoice); a real account settles it.

## Waiting on the owner

- **Toolbox:** which tools are missing for the first clients (a law firm, an agency, a copywriter each reach for
  different ones). Each is one function. And whether outside AI tools should be let in to call them (MCP): the list
  is ready, an outside key is not.
Only if the owner asks for finance work: payroll tax tables (withholding is one configurable rate; needs the countries
and each year's official tables).
Provider keys (none yet) · Dodo wallet top-up products (`PX_DODO_WALLET_PRODUCT_IDS`; until
then a real client can send work to our people only after staff add credit on the desk's client page) and plan products · the real
price per human touch · real operators · lawyers per country · an independent security review · simulation numbers
(below) · deleting a business: how long its books and its ledger are kept, then what is removed.

## Decided by default (the owner can change any of these)
**The map editor (2026-12-31):** a business's own part is data, with versions; what is built in can't be changed or taken out ·
only the owner, admins and our people who look after a business change its map, and an admin limited to some departments
doesn't · ours publish at once with a notice, except what hides something with records, opens something to more people or
loosens an action, which asks the owner · ours never see a record, only how many · a taken-away record can be put back for
30 days, then it is gone · at most 60 own things, 60 details each, 50,000 records a business · an email address and a phone
number always count as about a person, and are cleared when that person asks to be forgotten; the record itself stays · what
is for the owner and admins only never reaches the assistant, even when the owner asks it, because the conversation is kept ·
a customer and a person are the same record, so an own detail on either shows on both · ready-made pieces are called a starting
point on the screen.
**The ontology for programs (2026-12-31):** a key never sees pay or staff records and is never an admin, even when the owner
made it · only the owner and admins make keys · a key lasts a week, 30 days, 90 days or a year, never for ever, and a
business has at most 20 working ones · a program asks for one thing at a time and can't answer a card · lowering an ad's
budget and replying to a customer are left out, because our screens do those at once · a person limited to some departments
may use the address and sees only those · an editor no longer sees a card about pay in the Twin at all, as on the Decisions
page.
**Live (2026-12-28):** it is the fourth fixed place in a client's menu, after Home · nothing moves for show: a beat only while
a job runs, a bar only where steps can be counted, so a quiet business looks quiet · what waits for a customer or a supplier
is not counted as working · "say yes to several" offers only cards with nothing to pay, choose or write down, lists each one
first, and never includes one that came in meanwhile · a client sees the first names of our people who work for them, whether
they are at their desk and what they did, and how many minutes it took · our people see a client's work by kind, never a
customer's name or a message · "here now" means used in the last few minutes, and is not kept as a history · Today sits beside
the chart on the Live page, not in the menu, and Home only links to it · Home shows "Get set up" under what waits, unless
nothing waits · the yes on Home and "say yes to several" leave out what pays money and what can't be taken back: those are
opened first · the button names what the yes does, from the action itself.
**Support (2026-12-28):** the public help page is closed until the client opens it · replies are promised in 2, 8, 24 and
72 hours (urgent, high, normal, low); each client can change them · a question that stays quiet for 7 days after an answer
closes by itself (0 = never) and opens again when the customer writes · the customer's page works for 90 days after it is
solved · its link goes only by email, never shown to whoever filled in the form · asking us is free and we aim to answer
within 24 hours · handing a customer's question to our team costs the usual touch · the customer's next message comes back
to the client, unless they chose "always" · our people see the one question and the customer's first name, never the
address or the client's notes · the AI's words sent as they are stay labelled as AI; words a person wrote or changed are
not · what people write in a website's contact form becomes a support question.
**The world outside (2026-12-28):** told at once only when the title plainly says the work and a known maker, a company's own
launch or two separate sites stand behind it, marked "Not checked by a person yet"; everything else waits for our people,
because on a month of real news votes alone picked four wrong ones out of four · at most 3 new items a day per kind of work and one notice a day ·
until the deals show it, 1 in 4 of those customers is assumed to go (they can pick 1 in 10 or half) and a lower price to
keep half of them · the price we suggest is halfway to the lowest one that still pays · words are written once for every
client who sells that work, so they never name a client · only free sources without a key · nothing older than 45 days.
**Checks in the plan (2026-12-28):** each month the plan includes checks by our people: Free 5, Autopilot 20, Growth 80,
Scale 300. The numbers stand in one place (`checks_per_month` in `spine/billing/plans.py`), and one client can get another
number through `Business.terms`; "no limit" works too · one check is one thing our people finish, whatever it is (a review,
an answer, a piece of work by hand) · they pay first, the help balance only after them · a check is set aside when the work
goes over and given back when the client takes it back or we hand it back · a month is a calendar month (UTC), and what is
left does not carry over · when they are used the client hears it once that month, with the day new ones come; a press then
offers to send it by itself on that day, or to add money · on that day, or on a bigger plan, what waited goes over without
another press, the most urgent first.
**Three ways to review (2026-12-28):** our people answer *for* the client: a yes from them sends it, and they may fix
the words first · beyond the checks in the plan it costs what any touch costs (25 cents,
`PX_HELP_TOUCH_PRICE_USD_CENTS`), from the help balance, and only when it is done · one press sends, because the price stands beside the button and "Undo" follows it · with
nothing left in the plan or the balance nothing goes over: pressing opens the way to add money and it goes once that is in; what a standing choice
would send stays with the client and they are told, once a day · "always" takes the ones of that kind that wait now too ·
"Send all" takes the most urgent first, as far as the plan and the balance reach, up to 1,000 in one press · anyone who may answer a card can send that one; only the owner or an admin can choose "always" · the
newest choice wins: "everything" also covers the kind it was pressed on · a post the client puts out by hand from their
own login never goes to us · large payments still need their second yes · an answer that didn't come in time goes back
as missed, with a notice · the practice company starts with 15 USD of practice credit so the choices can be tried.
**The base (2026-12-27):** Panelo's Base UI edition, not its own library, which is still a beta · its kit that lets AI agents
operate a screen is on that beta too, so it is left out for now · our names and colours for platforms, no logos of
others · the "chance" of a deal is the one its step has in the pipeline settings · the paid Panelo templates were not used.
**The look (2026-12-27):** ink is the colour of the main button · a business with no colour of its own gets ink
on its pages, pictures and emails, where it used to get a blue; one that chose a colour keeps it, and nothing already
saved was changed · a client's own website keeps its theme; only its links turn to plain underlined text when the
business's colour can't be read as words · the serif is for names and welcomes, not for page titles inside the app ·
it starts as the device is set, and each person can choose light or dark · the drawing behind sign-in is ours, made
of dots in code; no logo or drawing from the pictures was used.
**Toolbox (2026-12-30):** it is its own area called "Toolbox", because "Tools" already means connected apps · any
member may use it; each sees their own results, the owner and admins everyone's · what a tool made is kept 7 days, the
line about it 30 days, the files handed in not at all · at most 1,000 uses a day for one business, to stop a runaway
loop, with no price on it · a tool allowed more than a minute waits in the queue, and one that takes a password never
does · a web page or drawing a tool made is only downloaded, never shown from our address · no AGPL library (so no
PyMuPDF or Ghostscript) and no iPhone photos (HEIC) until that encoder's licence is checked · Rust comes through
libraries others maintain; we build no Rust of our own until the desk's "How they run" shows a function worth it ·
the assistant is offered only the functions that need no file · our employees' own use keeps nothing.
**Posts (2026-12-27):** a yes covers the words and the pictures, not the hour: changing only the time keeps it · a
practice account is used only where no real account of that platform was ever connected · when the chosen account's
login runs out its posts wait, they never go to another account · our employees may send a failed post again (its words
were approved) and remind a client once a day about each thing, nothing more · a post that may already be out is the
client's to answer · posts people wrote themselves are never rewritten by AI unless they ask · changing the words on
one platform changes them on the others that had the same words, unless the person switches that off.
**Screens (2026-12-26):** what people are paid (numbers, payroll and job offers waiting for a yes) is for the owner and
admins; an action says so with `pay=True` · someone who may only look reads whose yes a card needs instead of seeing
buttons · a tab names its department or least role in `meta.ts` and is left out for those it is not for · a business's
first money limit is about 50 USD in round numbers of its own currency, four times that a day · living website: memory
is off until the owner approves it and the visitor agrees; 10% of visitors are the comparison group · a professional
who is turned down or stopped gets our reason word for word by email. · a journalist who was offered a story
and an event people signed up for can't be deleted · a website comes off the internet before it can be deleted, both by
the owner only · a partner's share is earned the moment a month is charged, and staff mark it paid by typing nothing but
the bank's reference.
**Ontology (step D):** a client and a person are the same `contacts` row: "client" is the contact as a buyer (what the
cash loop, quotes, subscriptions and customer success link to), "person" the contact as a human (leads, people at a
client, messages, meetings, tickets, outreach) · an expense is a bill or a team member's claim · a rule is what the
business wrote down: a pack's gate (`pack_rules`, named by its pack key), who is asked first (`help_rules`), its
compliance date rules (`compliance_rules`) · a contract's proposal is the one whose quote was accepted, else the newest
· a project's contract is the deal's newest customer contract · a payment that settles several invoices records the
first (the rest are in the journal) · links are only filled when empty, never overwritten · `strategy.change_price`
acts on the price test (the book line is its payload) · connected apps are a pack (`spine.apps`) so the one action on
them has a playbook, verifier and grade; like the calendar and the browser, the activation contract leaves it out
(it acts only when a person asks, and asks first every time).
**GST (India):** a customer's billing details (legal name, address, GSTIN, state) live in finance
(`fin_billing_details`), not on the contact · the place of supply is the customer's state (from the GSTIN, else the
state given); with no address on record it is the supplier's own state (IGST Act s.12(2)); a customer abroad is IGST
(exports under a letter of undertaking, at 0%, are not handled) · the odd paisa of a halved tax goes to SGST · the
journal still books one tax account; the split is on the invoice · erasing a person deletes their billing details, but
issued invoices keep the details they were issued with (tax law asks for them to be kept).
**Google Chat, Meet, Workspace admin:** read only, with the narrowest read scopes Google publishes for each (Chat:
spaces, messages, members; Meet: `meetings.space.readonly`; directory: users, groups, group members) · Chat history is
the 30 newest messages, asked for with `orderBy=create_time DESC` (the form the discovery text gives) and shown oldest
first · a meeting's transcript is read up to 20 pages of 100 lines or 20,000 characters, speakers named from its
participants ("Someone" otherwise) · Google deletes a meeting's record 30 days after it ends (discovery
`expireTime`) · the directory searches the signed-in administrator's whole organisation (`customer=my_customer`) ·
the note in `docs/DEPLOY.md` that the Chat API needs its configuration page filled in is from memory, not from the
discovery document.
**Invoice PDFs:** drawn with fpdf2 (LGPL-3.0, used unmodified as a library) · one signatory line, no signature image
(a digital signature needs the owner's certificate) · a draft's PDF shows how to pay by transfer but no payment link
(the link is made when the invoice is sent) · an invoice issued before PDFs were kept is drawn again from what it was
issued with · amounts are not also written in words.
**Platform bounces:** read from a mailbox (IMAP), so any provider that returns reports by mail works · only a
permanent failure (5.x.x, not 5.2.2 "mailbox full") marks an address dead · the address is marked dead only in the
business that sent the mail, never across businesses · notes kept 30 days.
**Village in 3D:** people may look at every listed member's public card, but writing to one still takes a shortlist, so
agents still never browse the market · a business not checked yet can look round, not search · a plot is a member's
from the day it joins, so houses never move · storeys show paid deals (1, 2 from 2, 3 from 7), lit windows mean open
now, roof colour is the main trade (on the desk: who looks after them) · the desk shows an operator only their round
and the queue numbers, never what the work is before they take it · red on the desk: urgent, or waiting 2 hours ·
no WebGL, or reduced motion: the lists beside the map do everything the map does · an employee without a business
lands on `/desk` when signing in (`desk` in `/auth/me`) · one new library, `three`, loaded only by the village.
**Simulation, marketing goals:** a goal on new subscribers or new leads counts new contacts who reach that stage,
using the share measured among the business's new contacts at least 7 days old · existing contacts who move up later
aren't counted, so the figure leans low, and the card says so · a question only about subscribers or leads runs
without sales records and says revenue can't be worked out yet; one that also asks about money still needs them ·
such a question's first line is about new contacts, then revenue if it can be worked out · an effect on a goal that is
certain or out of reach is shown against the typical result (it was shown against the target, which read wrong) ·
awareness and reputation goals (followers, reach, ratings) are not simulated.
**Campaign what-ifs:** a contact belongs to the campaign and platform of its first touch · shares are weighted like
every driver (8-week half-life, 52-week window) · "spend a month" is the last four weeks scaled to a month · a scaled
campaign's ad spend scales with it · campaigns and channels can't be mixed in one question (they overlap) · a
campaign question that names no target is checked against the active growth goal (the what-if endpoint also takes
the goal's deadline as its months) · named guesses: contacts follow effort, money keeps buying at the campaign's own
cost per lead with no diminishing returns, and its contacts convert at the business's usual rates · a new campaign or
one that has brought nobody gets no number.
**Bounce webhooks:** formats and checks from each provider's own library (versions in `bounce_webhooks.py`), not from
memory, except two words: Mailgun's `severity` "permanent" (the library types it only as a string) and SendGrid's
`dropped` reason "Bounced Address" (seen in its library's test data) · what counts as dead: Resend `bounce.type`
Permanent; Postmark `HardBounce` and `BadEmailAddress`; SendGrid `bounce` (not `blocked`) and `dropped` for a bounced
address; Mailgun `failed` with severity permanent · a report goes to the business whose mail it names by Message-ID
(when sent to that address), else to the one that last mailed that address in the week before the report · Postmark
signs nothing, so its webhook must carry a basic-auth password · replays are harmless (marking is idempotent), so only
Resend's (5 minutes) and Mailgun's (15 minutes) own time limits are applied.
**Earlier:** flat 25 cents per touch (`PX_HELP_TOUCH_PRICE_USD_CENTS`), fixed per wallet at each top-up · top-ups 15/20/50 USD ·
routing to the team is free · an empty wallet keeps work with the founder · retainer deal value = the monthly fee ·
forecast half-life 8 weeks (4 when the change detector fires) · simulation guesses: price elasticity -0.5, marketing
0.5 extra deals per 100k a month with diminishing returns, a salesperson ramps over 3 months to 1 deal a month,
customers pay about 1 month after invoice.

## How to run

**To see the whole product (any Mac or Linux computer, not as root):** `make look`, or `infra/scripts/look.sh`. It
installs, builds, starts its own PostgreSQL on port 55433, fills it with practice businesses, and prints one address
(http://localhost:8010, or the next free port up to 8014) with five sign-ins: three clients, our employee, our
staff. The client who sells data (`data@village.example`) has a made-up new tool out against it: What if, World outside.
While it runs it reads the public news and figures for real.
Everything it makes is in `.look/` (never committed; the sign-ins are in `.look/sign-in.txt`, the emails it writes in
`.look/mail/`). It reads no `.env`, so no real key is used. `look.sh stop` keeps the data; `look.sh reset` throws it
away. Give the owner that address after every piece of work they may want to try.

**Cloud session:** `.claude/settings.json` runs `infra/scripts/cloud-start.sh` at start. It installs uv and the
backend's packages and starts PostgreSQL 18 + pgvector on port 5433 with the non-superuser role `projectx` and the
databases `projectx` and `projectx_test`, and sets `PX_TEST_DATABASE_URL`. Its log is in `/tmp/projectx-start/`. If it
says PostgreSQL 18 could not be installed (the cloud network may refuse the PostgreSQL apt repository), it falls back
to the newest Postgres there is with a stand-in `uuidv7()`; CI on GitHub (PostgreSQL 18) stays the real check. Run by
hand, or on another port: `PX_PG_PORT=5434 bash infra/scripts/cloud-start.sh --force`, then
`export PX_TEST_DATABASE_URL=postgresql+asyncpg://projectx:projectx@localhost:5434/projectx_test`.

**Locally (macOS):** `PGPORT=5433 ./infra/scripts/dev-db.sh start`, then
`export PX_TEST_DATABASE_URL=postgresql+asyncpg://projectx:projectx@localhost:5433/projectx_test`.

**Checks** (all must pass before a commit; the full suite takes about 2 minutes):

    infra/scripts/check-backend.sh            # ruff, format check, mypy, pytest; extra args go to pytest

**New migration:** `export PX_DATABASE_URL=$PX_TEST_DATABASE_URL; cd backend; uv run alembic upgrade head;
uv run alembic revision --autogenerate --rev-id 0073 -m "..."; unset PX_DATABASE_URL`. Check it creates only what you
expect, and for every new tenant table add the `enable_rls_statements` loop at the end of `upgrade()` (a test fails
otherwise). A platform-wide table (no `business_id`) gets no RLS but needs test cleanup (see the autouse fixture in
`tests/test_sops.py`).

## Gotchas
- Run pytest with `< /dev/null`.
- The role `projectx` may not create databases; tests use the existing `projectx_test`.
- Tenant tables need RLS; no personal details in ledger events; only registered event types.
- A module whose import registers events must be imported by `load_modules()` (its department's `module.py`), or the
  event is unknown until something imports it lazily.
  The same goes for actions and executors: the worker only runs `load_modules()`, never the API's imports.
- If port 5433 is taken, start ours on another with `PX_PG_PORT`.
- Two tests compare the exact set of fields in an answer (`test_human_help` packet, `test_packs_and_loops` parts):
  adding a field means adding it there.
- Known flaky: the practice test in `test_blueprint_gaps` fails about 1 in 10 (random business id); rerun. (The renewal
  test in `test_success` was flaky too, two renewals ending the same day; fixed 2026-12-18.)
- The ledger holds one lock per business from a transaction's first entry until it commits, so two jobs of one
  business can deadlock when they also lock other rows in another order; the worker retries the loser 3 s later. In a
  test, approve one decision and run the worker before approving the next, or the retry isn't due when it stops.
- Commit trailer: whatever the session gives.
