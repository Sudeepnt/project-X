# Project X — build plan and status

Project X is an operating system that runs a whole company with AI agents. This repository holds
the **spine** (the parts every department shares) and the **modules** (one per department).
The first module is **GTM** (go-to-market): brand, goals, campaigns, content, publishing, CRM,
nurture, analytics and learning. Its first customer is Bought (a media business).

This file is the source of truth for what is built and what is next. Update it with every milestone.

## Non-negotiable rules (from the master blueprint)

1. **Closed loops only.** Every pack starts on a trigger, ends in a measured outcome, writes that
   outcome to the ledger, and changes how it runs next time.
2. **The policy engine is plain code.** Every agent action is sorted into
   `NEVER < DRAFT < ASK_FIRST < RUN_AND_TELL < RUN` before it runs. One-way doors (money out,
   contracts, filings, public statements that are new in kind) never go above `ASK_FIRST`.
3. **Agents never hold keys.** Credentials live encrypted in the vault; adapters borrow them for
   one call, and every borrow is logged.
4. **Numbers come from code.** A model may explain a number; it never produces one. Reports are
   computed first and narrated second, with figures filled in by code.
5. **One business, one sealed room.** Every tenant table carries `business_id` and is protected by
   PostgreSQL row-level security, not only by application filters.
6. **No PII in the ledger.** The ledger is append-only and permanent, so it stores ids, never
   names or emails. Erasure requests delete PII from mutable tables; the ledger stays intact.
7. **Cost first.** Every model call goes through the gateway: cheapest rung first, verifier
   checks, escalate only on failure, every call logged with its cost, daily cap per business.
8. **Verifiers read outcomes from records**, never from what the agent says it did.

## Architecture in one picture

```
web/ (React cockpit)  ──HTTPS──>  backend/ FastAPI (api)  ──>  PostgreSQL 18 + pgvector
                                   backend/ worker (jobs, schedules, daily cycle)
                                   backend/ discord bot (community pack)

backend/src/projectx/
  kernel/    ids, time, money, errors, pagination          (no business logic)
  db/        engine, sessions, tenancy (RLS), base models
  spine/     identity, tenancy, ledger, jobs, policy, decisions, vault, gateway,
             blobs, notifications, billing, payments, cockpit, packs, memory
  modules/
    gtm/     brand, goals, campaigns, content, channels, crm, links, landing,
             email, inbox, analytics, experiments, ads, community, compliance, sales
```

A module plugs into the spine through one `Module` object that registers its action types,
ledger event types, API routers, job handlers, schedules, packs and cockpit contributions.
Future modules (finance, legal, people…) plug in the same way.

## Milestones

- [x] M0 Foundation: repo, tooling, CI, local Postgres 18, app skeleton, migrations
- [x] M1 Spine: identity + tenancy (RLS), ledger, jobs, policy + autonomy + decisions,
      vault, model gateway (Anthropic / OpenAI-compatible / offline), notifications, cockpit
- [x] M2 GTM core: brand book + ICP, CRM (stages, statuses, automations, deals),
      tracked links + attribution, landing pages + A/B, goals (diagnosis, feasibility, pacing,
      stop rules), campaign library + selection, content engine (themes, hooks, ratio,
      calendar, generation, checks, repurposing), publishing (adapters, OAuth, queue, limits,
      verification, simulator), inbox, email + sequences + newsletter, analytics + weekly
      report, experiments + learning memory, compliance, media kit
- [x] M3 Web cockpit: design system, shell, auth, onboarding, every module screen
- [x] M4 Phase 2/3: Discord bot, ads engine (Meta/Google) with caps, billing + plans + usage,
      unified social API mode, cross-business benchmarks (opt-in)
- [x] M5 Hardening: security headers/CSP, rate limits, performance, docs, deploy guide

## Status log

(Newest first.)

- 2026-12-31 — The map editor, asked for by the owner: each business's own part of the map, changed without a developer
  (`docs/ONTOLOGY.md`, "The map editor"). New `spine/map/`: the map as one document (`shape.py`: ids that never change, keys fixed once
  published, limits, `settle`, `seen_by`), the comparison in plain words with counts (`changes.py`), one draft and numbered
  versions with going back (`versions.py`), records, links and own details on built-in things (`records.py`), own actions through
  the policy engine with undo (`acts.py`), four ready-made pieces (`starters.py`). Migration 0079 (`map_versions`, `map_drafts`,
  `map_records`, `map_links`, `map_extras`, all RLS). A new flag on an action, `theirs_only`: asked by our people, so none of them
  can answer it. Retention, a person's export and erasure, the whole export, areas, the live view's list and the packs know
  the new tables. `spine/ontology/own.py` adds own types, properties, links and actions to the SDK for each asking. Screens: one editor
  for both sides (`web/src/components/map/`, React Flow and Dagre, loaded only when opened; a list does the same), "Your own
  records" (`web/src/hubs/own/`), and own details and records on customers, deals, jobs and invoices. The whole story was
  walked in a browser on both sides, also with a member let into one department; 96 views checked for contrast, names, order and
  target size in light, dark and on a phone. Closed on the way: cards about pay in `GET /help` for editors.
- 2026-12-31 — The business as objects for programs, asked for by the owner: the server half for the open-source Ontology SDK
  (`docs/ONTOLOGY.md`). New `spine/ontology/`: the map made from the Twin's registry and cut down to one person (`Sight`), object
  sets compiled to one database condition, keyset pages, exact sums, 16 actions through the screens' own functions (validated
  in a savepoint), the toolbox as functions, keys (hashed, read or ask, expiring, revocable, on the record), and errors in the
  SDK's shape. Migration 0078. Row rules now live in `spine/twin/rows.py` and hold for the Twin's pages too, which closed two
  leaks there (introductions between other businesses; cards about pay). Screen: "Your own programs". `test_sdk.py` fills every
  column of all 115 types and follows every link; `test_sdk_client.py` generates a typed client with the SDK's own generator,
  checks a program with TypeScript and runs it over a real connection, also in CI.
- 2026-12-30 — The toolbox, asked for by the owner: the tools people look for in a browser, built in, on open-source
  code, callable by the AI as functions (`docs/TOOLBOX.md`). New `spine/toolbox/`: one registry (`@tool`, typed options,
  a version, the engine and its licence), a runner that opens outside files in a process of its own (clean environment,
  limits on time, memory and size, `unshare -rn` where allowed), 78 functions in nine groups, the record of each use
  (`tool_runs`, RLS, a month; files a week under `toolbox/<business>/`), counts across businesses with no business in
  them (`tool_use`), and the AI's side (`ai.definitions`, `ai.call`). Migration 0077. The assistant gained a `use_tool`
  step; Drive files that are PDF or Office are read through `doc.to_text`. Screens: `/b/<id>/toolbox` and
  `/desk/toolbox`, forms drawn from each function's own schema. New dependencies: pypdf (moved from dev), pypdfium2,
  markitdown, python-calamine, xlsxwriter, pyoxipng, segno, zxing-cpp, markdown-it-py, markdownify, resvg-py, vtracer,
  pint; programs: LibreOffice, FFmpeg, Tesseract (Dockerfile and CI install them). 21 server tests (every function on a
  real file, hostile and broken files, a hung process, secrets, privacy, the queue, the AI's calls) and 5 screen tests;
  44 views checked for contrast, names, order and target size.

- 2026-12-28 — Checks by our people are in every plan (the owner's yes: clients already pay each month, so "Send" has to
  work from day one). Free 5, Autopilot 20, Growth 80, Scale 300 a month; they pay before the help balance, only finished
  work counts, and work taken back or handed back gives its check back. The line beside the buttons says how many are left,
  "People who help", "Who reviews what", the plan page and our desk show them, and a client hears once a month when they are
  used. Then one press sends the work by itself on the day the new ones come; that day, or a bigger plan, sends what waited.
  Migration 0076 (`help_items.included_in`), `wallet.means`, the metric `checks_per_month`.
- 2026-12-28 — The three choices right there, one press each (the owner: a client pays, so our people take care of most of it
  and the founder clicks as little as possible). Review, send to our team, always send now stand on every row, card, notice
  and answer that waits for a yes, in every section, instead of behind a card that had to be opened, and without the dialog
  that asked again. "Send all" and "Always send everything" stand above Waiting, Home and People who help. Each press can be
  undone, also "always", which puts back the choices as they were. An empty balance opens the way to add money, and what was
  pressed goes over once it is in. A support question goes the same way from its list. New: `GET /decisions?ids=`,
  `/decisions/terms`, `/decisions/send`, `/decisions/take-back`. A notice that asks for one yes carries that card.
- 2026-12-28 — The day by the hour, Home at one glance, and a yes that says what it does: three more things the same product
  showed us, built our way (`docs/DESIGN.md`, "Work that is seen happening").
  *Today* (Live, beside the chart; in each department, a line per agent; on the desk for our own people and for one client):
  meetings, departments, agents and people as lines across the hours, done behind the line of the present, planned ahead of
  it. A block opens what is in it, and each piece opens its card or its record. *Home*: the next meeting, four counts to
  press, and the first waiting card open with the words that would go out. What waits now stands above "Get set up".
  *The yes*: 43 actions name their button; a plain yes on Home or for several cards at once is no longer offered for what
  can't be taken back. No table was added.
  4 server tests and 8 screen tests; 48 views checked for contrast, names, order and target size.

- 2026-12-28 — Live, asked for by the owner ("what's happening with departments, what's happening in other agents", and for
  a client "what our employees are doing"), after a video of another product that shows its agents at work. What we took from
  it is in `docs/DESIGN.md`; how ours works is in `docs/LIVE.md`.
  *Client*: a new fixed place in the menu, Live: a chart of everyone (the owner and their team, the assistant, nine
  departments with 84 agents as small signs, the Project X people), a board per department whose cards move from next to
  done, the latest real work in small windows, one yes for several plain cards, and a page for what our people do for them.
  Home's "Your team" card is now "What everyone is doing" and changes by itself. *Our employees*: Live on the desk: each of
  us, on what and for whom, and every client's departments without their customers' names or words.
  No table was added: it reads the cards, the help items, the jobs, the ledger and a new `at_work` of each department.
  CI had failed on the support work because two test files each filled the practice village in one database; they share one
  now. 13 server tests and 12 screen tests; 36 views checked for contrast, names, order and target size.

- 2026-12-28 — Support, asked for by the owner ("a section for support tickets or solving customers' or clients'
  queries"), in both directions.
  *A client's customers ask the client* (`modules/ops`, `/b/<id>/support`): every question is a numbered conversation,
  from email, the website form, a new public help page or added by hand. Answer it, note something for the team, give it
  to a colleague, or one of the three ways (myself, our team, always our team). Promised reply times, how it's going, a
  help page (`/help/<business>`), and a page of their own for the customer (`/ticket/<link>`) to read, write back and
  rate. "Work and support" is now "Work" and "Support"; old links still arrive.
  *Our clients ask us* (`spine/support`, `/b/<id>/ask-us`, "Contact Project X" in the person's menu): free, with the
  screen they came from. Our employees see both on `/desk/support`: clients waiting for us with their words, and whose
  customers wait, in numbers only.
  Migration `0075`; `projectx seed-support` fills the practice village and `make look` runs it.
  Fixed on the way: a client's private notes no longer show to our people, and a draft a person rewrote is no longer
  labelled as the AI's words.
- 2026-12-28 — `make look` has a client who sells data, with a made-up new tool out against it, so "World outside" has
  something to show the first time it is opened. A copy that is already filled gets the new client too
  (`seed_data_client.py`, `projectx seed-data-client`).
- 2026-12-28 — The world outside tried on real sources. Weighing was wrong on real news: of 519 releases in a month it kept
  90 loose matches and 4 sure ones, and all 4 sure ones were wrong. Now it keeps 17, 14 of them right. On the two months before,
  which the rules had not been fitted to, about 3 in 4 were right and the only one told at once (a company launching an AI
  video editor) was too. Loose words are marked in `work.py`, votes and stars are no longer proof, adult and gambling pages are
  dropped, Hacker News is read whole in one question, "slow down" is waited out once, a missing exchange rate is no longer a
  fault, and only sources that answered are named to a client. GDELT refused this address. Real headlines are in
  `test_world.py`.
- 2026-12-28 — The simulation reads every department and the world outside, asked for by the owner. New `spine/world/`
  (kinds of work, free sources, weighing by word lists, price rises, exchange rates), `strategy/sells.py` and `outside.py`
  (what a release means in the client's own figures, and the price to charge), `engine/ahead.py` (open deals, bills, tax,
  pay, people) and `engine/knows.py` (how fresh each department is); migration 0074. Screens: What if → "World outside" and
  "What it knows"; Desk → "World outside". Fixed on the way: amounts in a currency without a rate were counted as if they
  were the business's own; two looks at the same moment could wipe the newest opinion. Tests: `test_world.py`,
  `test_sim_ahead.py`, `world.test.tsx`.
- 2026-12-28 — Three ways to review, asked for by the owner: every waiting card offers "Review it myself", "Send to
  Project X team" and "Always send to Project X team" (`spine/bench/review.py`, `POST /decisions/{id}/review`,
  `GET /help/kinds`, migration 0073). Cards with our people leave the client's counts, reminders and the cockpit, and
  come back with an answer or a reason. Our people see the full card with words and pictures, change it, and see what
  is due first (`decisions.wanted_by`, `bench_queue.due_at`). Tests: `test_three_ways_to_review.py`, `review.test.tsx`.
- 2026-12-27 — Panelo UI (MIT) is the base of every screen, the owner's choice: its code copied into
  `web/src/components/panelo`, our shared parts rebuilt on it (Base UI instead of Radix), its frame, and its dashboards
  for Home, Analytics, Sales, Posts, Inbox, Audience, Waiting for you and Sign in, with our data only.
  `/gtm/analytics/overview` also returns the days before; `/gtm/sales/overview` names each step and how often it is won;
  a lead known only by a handle shows it. Pages and emails the server makes moved from cream to the same quiet grey.
  Checked: 160 client pages in light, dark and on a phone, 13 desk pages the same way, sign-in, with axe.
- 2026-12-27 — One command to see the whole product: `make look` (`infra/scripts/look.sh`). Its own database, port and
  folder, four sign-ins, no real key, every email caught. Tried from a fresh copy as an ordinary user on Linux.
- 2026-12-27 — A new look for every screen, page and email, from the owner's pictures (`docs/DESIGN.md`): paper, white
  sheets, ink, one floating side panel for clients and for our employees, small capitals for labels, a serif for names.
  Three typefaces come with the app, nothing is loaded from outside. The look of what the server makes is in one place
  (`spine/look.py`), so the old blue is gone from pages, pictures and emails. Fixed on the way: dead links showed bare
  text or code; pale text on done, closed and retired things; tables that a keyboard could not scroll; a file field
  hidden inside a button; search results that opened scrolled past the best match; a long business name running out of
  the bar on a phone; pale words in one website theme.
- 2026-12-27 — Social media posts, from idea to posted, on both sides (`docs/POSTS.md`): own words and own files, a
  look at each platform, the yes on the post itself, change the time, stop, take down, post by hand; a desk page over
  every business our people look after, and the list of what each platform still needs from us. Fixed: a moved post
  kept its old time, a post that was put away still went out, with several accounts the choice was left to chance, and
  the card in "Waiting for you" showed neither the pictures nor the later parts of a thread.
- 2026-12-26 — The last small gaps: trademarks, licences, talks, journalists, events, calendar events and websites can
  be corrected and removed (`tests/test_change_and_remove.py`); a website has its own contact details, colour and a
  line per page for search engines; partners are emailed our answer, see what they earned, and staff record what was
  paid (`pack_earnings`, 0072).
- 2026-12-26 — Screens for everything, the living website and the simulation's own opinions (see the handoff for the
  map). Areas, desk pages and public pages are folders the app finds by itself; `docs/FUTURE.md` says where each
  likely change goes. Walked through in a real browser as a founder (laptop and phone), a brand-new client, a viewer,
  an editor, a member limited to marketing, an operator, staff, an outside expert, and a website visitor who comes
  back a day later. Fixed on the way, among others: editors and viewers could open the payroll approval and an editor
  could approve it; amounts were a hundred times off in currencies without cents; a new client's public pages crashed;
  a new client could not reach their home. Now also: ask the simulation anything by putting your own guess on it, staff
  can turn down or stop a professional and take an operator off a business, and an expert gets mail when something
  waits. Migrations to 0071.

- 2026-12-24 — Screens: Tools for clients (`web/src/pages/tools.tsx` on `spine/apps`), and for employees a frame
  around the desk with How work is done and Team (`web/src/pages/desk-pages.tsx` on `bench/sops`, `bench/operators`).
  Backend: `PUT /bench/operators` takes an email in place of a user id; `GET /bench/operators` also gives each
  person's email and the departments that have work written down. After signing in at another app, people land on
  Tools (the callback's `/settings/apps` forwards there). Walked through in a browser: connect with a key, change
  what the AI may do, disconnect, the own-app form when one click isn't set up, add an employee, make them a
  specialist, publish new steps.

- 2026-12-23 — The village in 3D, with a client side and an employee side (the owner asked for both). Backend:
  `GET /b/{id}/network/village/map` (public cards, fixed plots, open now, your deals as roads) and `GET /village/desk`
  (an operator's round and queue; for staff also checks, disputes and the team), `desk` in `/auth/me`, and
  `projectx seed-village`. Web: `web/src/village/` (street plan, three.js scene, panels), pages `village`, `desk`,
  `help`, `what-if`. Day and night follow the theme; it works on a phone; without 3D the lists do the same job. Walked
  through in a real browser on the practice village: search, compare, open a deal room, message, offer, accept, sign,
  rate, introduce, set limits, ask a person, try a campaign change; and take work, finish it, hand it back, check a
  new business, settle a dispute. Fixed on the way: in development `/login` was forwarded to the API as a short link.
  3 new backend tests, 9 web tests.

- 2026-12-20 — Campaign what-ifs (`strategy/engine/campaigns.py`, `GET /engine/campaigns`,
  `POST /engine/campaigns/what-if`). Each campaign's and each channel's share of new contacts is measured from the
  contacts it brought (the campaign and platform of their first touch, recent weeks counting more), and a campaign
  with ads gets its own spend a month and cost per lead. Stopping, scaling or putting money into one becomes the
  engine's ordinary levers, with its guesses named on the card; one that has brought nobody, or hasn't run, gets no
  number. Every what-if (campaigns, prices, hires) now runs next to carrying on as now on the same futures, and the
  card says the difference ("new contacts about 17 instead of 224"). Plain words work with a model or without one
  ("stop posting on TikTok", "double the newsletter campaign", "put 20,000 more a month into Instagram", "cut TikTok
  by half"). A campaign question with no target is checked against the active growth goal. A live run on the demo
  company fixed two things: unchanged odds read "0% likely instead of 0%" (now "either way"), and "start a YouTube
  campaign" got an unrelated forecast (now: nothing measured to go on). 20 new tests.

- 2026-12-19 — The simulation scores marketing goals (`strategy/engine/`, `docs/SIMULATION.md`). A growth goal on new
  subscribers or new leads used to get "no goal to score", though the engine simulates new contacts every week. Now
  each business's records show when every contact first reached the subscriber and lead stages (as the growth goals
  count them), two measured shares turn simulated new contacts into those counts, and a question only about them runs
  before anything is sold (revenue is said to be not yet workable). The default questions score such a goal, the
  cheapest change for it is more new leads, and plain-words questions ("600 new subscribers by March", "30% more
  leads") are read without a model too. A live run on the demo company (`seed-demo`, the API, every engine call over
  HTTP, all under 1.6 s) found three things a person would trip on, now fixed: a question about subscribers led with
  revenue; "30% more leads" was ignored when no model is set up; and "raise new leads by 20%: moves the typical result
  by about 8%" meant 8% of the target, not of the typical result (it is about 20%). The card now says "Raise new leads
  a week by 20%" rather than "Raise by 20% new leads a week". 10 new tests.

- 2026-12-18 — QuickBooks checked against Intuit's own SDK (`ipp-v3-java-data` and `-devkit` 6.7.0, Maven
  Central): the field names of invoices, credit notes, payments, customers, items, accounts and tax codes, the values
  used (`TaxExcluded`, `SalesItemLineDetail`, `Invoice`, `CreditMemo`, `Service`, `NonInventory`, `Bank`, `Other
  Current Asset`), the address, minor version 75 and `requestid` all match. The SDK voids with `include=void` where
  the sync sends `operation=void`; left for a real account to settle. Zoho Books' India fields and `gst_treatment`
  values match Zoho's OpenAPI documents as a generated npm package carries them; the place-of-supply code form is not
  stated there.

- 2026-12-18 — Bounce webhooks (`spine/mailbox/bounce_webhooks.py`, migration 0066): Resend, Postmark, SendGrid
  and Mailgun keep delivery reports and post them to a webhook instead of returning them by mail, so the bounce
  mailbox never saw them. `POST /webhooks/mail/{provider}` takes them once that provider's secret is set, checked as
  each provider's own library checks them (read from the packages on npm and PyPI: Standard Webhooks for Resend,
  basic auth for Postmark, ECDSA for SendGrid, tested against SendGrid's own signed samples, HMAC for Mailgun). Only
  an address that can't take mail at all counts, and only for an address the platform mailed: the business is the one
  whose mail the report names, else the one that last mailed it in the week before. 4 new tests.

- 2026-12-18 — Google checked against Google's own API descriptions (the discovery documents at
  `*.googleapis.com/$discovery/rest`, which the cloud network can reach; revisions of 15 to 17 Dec 2026): every
  Google scope in the code exists, the seven Google app addresses match published methods, as do the calendar,
  Gmail and Google Ads calls (Ads v25 is current). The YouTube note was out of date: videos from unverified projects
  are no longer kept private, but uploads have their own quota, by default 100 a day for the platform's whole Google
  project (noted in `docs/DEPLOY.md`). Google Chat, Google Meet and Google Workspace admin left the hubs: each signs
  in with Google, read only, and the AI can list Chat spaces and read one, list recent meetings and read what was said
  (from the transcript, speakers named), and find people in the organisation. 4 new tests.

- 2026-12-18 — Live smoke run (`infra/scripts/smoke.sh`, `infra/smoke/`): the API and the worker against a real
  database and a local mail catcher, driven by HTTP only: sign-up, a business, three practice channels, the brand book
  drafted by the worker, cockpit, help, activation, GST settings, a client in another state, deal, proposal, won,
  contract and invoice by the worker, the approval card, the invoice sent with IGST and its PDF in the email, payment,
  invoice paid, balanced books, the client's whole view. All pass; the slowest call is 200 ms (rendering a PDF).
  Found and fixed: an Indian business without a GSTIN sent a PDF titled "Tax invoice" with "Place of supply: Outside
  India" beside CGST and SGST; it is now a plain invoice ("Not given" when the place is unknown), and the approval
  card says the GSTIN is missing. fontTools logged every table of every subset font into the worker's log: quieted.

- 2026-12-18 — MCP servers on the older transport (HTTP+SSE, protocol 2024-11-05, often an address ending `/sse`)
  now connect. As the spec's compatibility note says: an initialize POST refused with 400, 404 or 405 is followed by a
  GET that opens an event stream; its first event names where requests go (refused unless it is the same server, as
  the sign-in token goes there), and answers are read off the stream, skipping pings and the server's own requests.
  The protocol version the server agreed to is now the one sent on later requests. Sessions close their stream when
  done (`async with mcp.Session(...)`).

- 2026-12-18 — Bounces of mail sent from the platform's address (`spine/mailbox/platform_bounces.py`, migration
  0065). A business with no mailbox or mail server of its own sends from the platform's address, so reports of failed
  delivery came back to the platform and nobody read them. Now each such mail is noted (Message-ID, business, a keyed
  hash of the address; dropped after 30 days), platform mail names `PX_BOUNCE_ADDRESS` as its envelope sender, and
  the bounce mailbox (`PX_BOUNCE_IMAP_*`) is read every 10 minutes. A report counts only for the address the noted
  mail went to; a full mailbox or a busy server doesn't count. However a dead address is found, the person's
  sequences now stop (`gtm.stop_after_bounce`), not only when the business's own mailbox gets the report.

- 2026-12-18 — Invoices as PDFs (`finance/invoice_pdf.py`, fpdf2). An Indian tax invoice shows what the GST rules ask
  of one: supplier and recipient with address, GSTIN and state, number and date, place of supply, reverse charge, each
  line with its SAC, the taxable value, each tax with rate and amount, the total, and the signatory line; elsewhere a
  plain invoice with the parts that apply. Text is real (searchable), in the bundled brand font, so ₹ prints. Issuing
  keeps the PDF as sent (`invoices/{business}/`, removed with the business's files) and attaches it to the email:
  queued emails now carry attachments as blob keys, not bytes. `GET /finance/invoices/{id}/pdf` serves the kept copy,
  or for a draft one drawn from today's details marked "Draft". The stored-files guard now follows key functions.

- 2026-12-18 — GST on invoices (`finance/gst.py`, migration 0064). The business's legal name, address, GSTIN (checked,
  check character included; its state comes from it), state and SAC go in finance settings; a customer's billing
  details (legal name, address, country, GSTIN, state) in `PUT /finance/customers/{id}/billing`. An Indian invoice
  records its place of supply and the taxes that make up its tax: CGST and SGST (UTGST in a union territory without
  a legislature) within a state, IGST between states and abroad. Issuing keeps a copy of seller and buyer, so later
  edits don't change it; the email lists each tax. The books sync now asks for one tax per rate and kind: the GST group
  within the state and the IGST tax between states, picked by name where the app has both, and tells Zoho Books the
  place of supply and the customer's GST status. Before, every invoice at 18% went to one tax. Erasing a person deletes
  their billing details.

- 2026-12-18 — `docs/DEPLOY.md` lists every sign-in callback and webhook to register: the business's own mailbox
  (Gmail, Outlook), connected apps (one address for all), approvals on the founder's WhatsApp, Razorpay and PayPal per
  business, payments that close a deal, Telegram. A test reads every route the server answers and fails if one is
  missing from the guide.

- 2026-12-18 — A business's files can be removed all at once. Every stored file lives under a prefix with the
  business's id (`spine/files.py`; a test reads every place the code stores a file and fails if one is elsewhere);
  both file stores can remove a folder (S3 a thousand objects per request). `projectx purge-files <id> --yes` removes
  them, only for a business that is no longer active. Deleting a business's records is not built: it needs the
  owner's decision on how long books and the ledger are kept.

- 2026-12-18 — A post goes out only with the words a person approved. The approval card and each scheduled post keep
  a fingerprint of the exact words and pictures (`gtm/content/approval.py`, migration 0063). Edited while its card
  waits: the card is replaced by one showing the new words. Edited after approval: its queued post stops and a person
  is asked about the new words. Changed by any other path: caught when the approval is carried out, and again just
  before posting. A stopped post that is approved again is sent under the new approval (before, a post once stopped
  could never be scheduled again, also after an undo). Editing is refused while a version is being posted.

- 2026-12-18 — A founder rule set to Never on sending calendar invitations made creating or moving an event with
  people on it fail (the code assumed the invite could never be held back). Now the event stands, nobody is emailed,
  and the ledger records why. A browser run held back by a rule, or by shadow mode, no longer sits as "waiting".

- 2026-12-18 — Connected apps are a pack (`spine.apps`, module spine, 83 packs). Its one action, writing into a
  connected app, was the only action whose pack wasn't registered, so it had no playbook, verifier or grade and
  owner-and-rules showed nothing for a connected app. Like the calendar and the browser it acts only when a person
  asks, so the activation contract still leaves it out; the write asks first every time. The ontology test now
  requires every action's pack to be registered.

- 2026-12-18 — The business ontology (founder's mandate, step D). The cash loop is one path: a contract records its
  proposal, a project its contract, an invoice its project and a payment its invoice (migration 0062, which also fills
  these in for earlier records). Four departments make those objects in their own jobs and in no fixed order, so
  `spine/twin/cash_loop.py` ties a deal's parts together, under a lock per deal, wherever one of them is made.
  `spine/twin/objects.py` names 110 kinds of object (the seven on the cash loop, the eight every one of them links to,
  and the rest), each with its department, tables, properties (money, dates, status and links marked; keys and
  secrets hidden) and links (foreign keys plus declared `*_id` columns). Every registered action acts on one kind and
  every pack names the kinds it works on; a test fails if a new action or pack isn't mapped, or a pack's action acts
  outside its kinds. `GET /twin/objects` is the map; `GET /twin/objects/{kind}/{id}` is one object whole: properties
  with values, links both ways, its place on the cash loop, the actions on it with their level and recent decisions,
  owner and rules per pack for this business (who does it, its written steps, its gate, the licensed expert, the
  department's specialist), and its trace (ledger events and decisions about it). Found on the way: milestone invoices
  had no deal, so job margins left their revenue out (fixed); the worker never loaded the connected-apps action, so an
  approved write to a connected app had no executor there (fixed). The cloud start script now actually starts Postgres
  (the server could not write its log).

- 2026-12-18 — Ready for cloud sessions: `docs/HANDOFF.md` rewritten as the one resume file (the owner's rules, the
  source summarised, state, next steps), `infra/scripts/cloud-start.sh` (SessionStart hook: uv, packages, PostgreSQL 18
  + pgvector on 5433) and `infra/scripts/check-backend.sh`. The risk register and demand checks now register their
  events at start (they did only when first used).

- 2026-12-17 — How the work is done, written down (`spine/sops.py`, migration 0061, `/sops`, `/bench/sops`), from the
  founder's mandate. Three layers, the closest one wins: the pack's playbook in code, the version a module specialist
  writes for every business, and the business's own steps. The gateway puts the steps in force and the lessons the founder
  approved in front of every model that does that pack's work; until now those lessons reached only the content writer.
  New steps make the pack earn working alone again (its actions drop one level). A specialist is an operator who owns one
  or more departments: their desk shows each pack's steps, how often its work was changed, turned down or undone (counts
  only), and what operators noted after doing it by hand. Those notes lose the names, addresses and numbers of the
  business, its team and its customers before they leave it. The scorecard shows hand minutes next to notes left.

- 2026-12-17 — The activation contract and shadow mode (`spine/activation/`, migration 0060, `/activation`), from the
  founder's mandate. Per pack: off, shadow, approve each, or by exception; an amount above which it asks (per pack or per
  action); a customer who never paid before asks; who is asked first and who takes over after how many hours. Checked in
  code on every proposal. Shadow mode lasts 14 days: agents prepare, nothing goes out, the founder marks each draft (or
  does the thing themselves, which marks it), and then gets a card with the score; under 9 in 10, or fewer than 5 marks,
  gets another week. "By exception" opens only with the clean record the autonomy rule already asks for. After the first
  contract (the cash loop and what already runs) a new pack starts only when the last one has been clean for 60 days.
  Owners only; every change is a new version. What a person does themselves is never blocked. A business that has agreed
  nothing works exactly as before: the contract is offered, filled in, not imposed.
  Every correction is now a test (`activation/cases.py`): proposing a value a person corrected, or exactly what was
  turned down, always asks and says what happened last time. Our own models learn from the corrected answer too; until
  now corrected work was left out of the training data.

- 2026-12-17 — The accountant's app kept in step: Zoho Books, QuickBooks, Xero (`finance/accounting.py`,
  `finance/books_sync.py`, migration 0059, `/finance/accounting-app`). From a day the owner chooses, customers, sent
  invoices, voids, credit notes and payments are copied there once each; payments the accountant records there come back,
  so nobody is reminded of an invoice they paid. It fills in the income account, bank account and taxes it can match and
  asks only for the rest. What an app refuses is listed in its own words and tried again; it doesn't hold up the others.
  Refund payouts are listed for the accountant, not copied. One tax per rate: where a country splits a rate by place
  (India's IGST against CGST and SGST), a total that comes out different is pointed out, not corrected.
  Fixed on the way: Zoho accounts outside the US (India included) could not connect at all; QuickBooks, Xero, Zoho Books,
  Mailchimp and DocuSign connections didn't keep which company or server they belong to, so no call could work; Xero's
  permission names changed in March 2026; two workers refreshing one sign-in at once could sign the business out.
  Zoho's and Xero's formats were checked against their published references; QuickBooks' can't be read without an
  account, so it is from memory. No real account has been tried with any of them.

- 2026-12-17 — Getting paid through Razorpay and PayPal as well as Stripe (`finance/providers.py`, `finance/collect.py`,
  migration 0058). One pay link per invoice opens the best connected provider for the currency (rupees: Razorpay first),
  with the others offered in the mail, plus bank or UPI details (`payment_details`, the free way). What was paid is read
  from the provider when the customer returns, when an event arrives, and by a regular check, so webhooks are optional;
  Stripe's and PayPal's are now switched on automatically. Subscriptions work at all three. An approved refund goes back
  by itself the way it was paid; refunds made in a provider's dashboard, provider fees (new account 6150) and payouts on
  the bank statement are booked or recognised. Disputes reach the owner with the deadline.
  Fixed on the way: Razorpay keys could be saved but nothing used them, and its events were refused; on Stripe accounts
  made since March 2025 renewals weren't tied to their subscription; only the first of several partial refunds counted
  and refunds were never booked; a provider error showed the customer a raw error page; an invoice could go out with no
  way to pay it (the approval now says so). Formats checked against the published docs; no real account tried yet.

- 2026-12-17 — The business's own mailbox, read and answered (`spine/mailbox/`, migration 0057). Until now the platform could
  only send. Connects free with any provider (address + app password; servers found from the address), or by signing in
  with Google or Microsoft (same app as the calendar; Gmail scopes need Google's verification before launch). Reads every
  3 minutes and never changes the mailbox. Customers become tickets (one per conversation), everyone else lands in the
  shared inbox with a drafted answer, newsletters are kept 90 days for searching, "unsubscribe" is obeyed, a reply stops
  sequences and marks outreach answered. Answers leave from the business's own address, in the same thread, with a copy in
  Sent. The assistant can search the mail. Old mail is never acted on. All one-to-one mail now uses the mailbox when there
  is one; otherwise it carries the business's name (it said "Project X" before) and answers go to the mailbox.
  Fixed on the way: one dead address stopped a whole newsletter; nothing ever marked an address as bounced although four
  places checked for it; a customer's own mail server setting could reach our internal network (now refused). Tested with
  real local IMAP and SMTP servers (`tests/mail_servers.py`) and by hand against pymap; no real Gmail, Outlook or Zoho
  account yet. Open: bounces of mail sent through the platform's own address need the mail provider's webhook.

- 2026-12-17 — Posts now come with their pictures, free. The pipeline never made any (`media` was always empty), so every
  Instagram, TikTok or Pinterest post would have been refused by the real platform; practice mode hid it. New
  `content/visuals.py` draws cards, carousels, PDF documents (LinkedIn) and short text videos (ffmpeg) in the brand's
  colours from the post's own words, with the open Inter font; files go to the asset library (tag `made`). The words on
  pictures pass the same brand and claims checks, and each platform version's own claims are now checked too. If a file
  can't be made, the words go out alone where the platform allows it; elsewhere a person is asked to attach one and the
  post is then proposed normally (`needs_media`). `POST /gtm/variants/{id}/picture` redraws with edited words. Docker
  image gains ffmpeg and Noto fonts. Also fixed: founder-message tests failed every evening (quiet hours). 501 tests.

- 2026-12-17 — Publishing made ready for real accounts. Found by reading every connector against the platforms' current
  docs (tests had only used mocks). Fixed: LinkedIn API version 202510 was retired on 15 Oct and the setting never
  reached the connector (now 202611 from settings; Graph v27.0; Google Ads v25, as v21 is retired); X and YouTube
  logins last 1 to 2 hours but were refreshed every 6 (now refreshed right before use, in their own transaction, because X
  cancels a used refresh token); Threads kept its one-hour login (now swapped for the 60-day one); Meta logins recorded
  the wrong expiry; LinkedIn text is escaped (an open bracket cut posts off). Media is really sent everywhere: X
  (images, video), LinkedIn (images, PDF carousel, video), Facebook (reels, albums, link cards), Threads (video,
  carousels), TikTok (file upload, photos), Pinterest (video, carousels), Telegram and Discord (files, long text split).
  New: Bluesky (app password), LinkedIn company pages (`PX_LINKEDIN_PAGES_ENABLED` once approved), board picker, pictures
  fitted to each platform (`content/images.py`). At most once: `gtm_posts.progress` (migration 0056) records finished
  steps, so a retry continues a half-posted thread; if a platform never answers, the post is looked up there or a person
  is asked (`POST /gtm/posts/{id}/live` or `/retry`). Posts stuck by a killed worker are picked up every 30 minutes;
  retries are capped. A platform that won't show a post back is marked `unverifiable`, not "checked". Not checked against
  docs: TikTok (its site doesn't answer from this network). 483 tests.

- 2026-12-16 — Human help (`spine/bench/`, migration 0055): agents and people work together from day one, as the
  BPO of the agentic era. Every card that waits for a person (approve, choose, a draft-only task), every approved
  action that fails ("take over"), every agent request to finalise something (`request_help`), and anything the
  founder asks for becomes a help item. The founder picks who handles it, once or always (`/help/{id}/send`, standing
  rules per action type, pack or `*`): themselves (the default), a named team member (editor or above), or a Project X
  operator. Operator touches are paid from a prepaid wallet: Dodo one-time top-ups ($15, $20, $50), credited only from
  verified webhooks and only by our own price list; a touch is held when the item reaches an operator, charged only
  when that operator finishes it, released when it is handed back or the founder does it first; an empty wallet keeps
  the work with the founder and says top up. Operators (`/api/v1/bench`): a named operator and backup per business
  (capacity 10), the backup sees unclaimed work after 2 hours and anyone after 4; before claiming they see only
  business, pack, kind and age, after it only that item and its card; they approve (with edits), reject, finish by
  hand, or hand back with a reason. Staff: operators, assignments, wallet credits ("we pay for our own mistakes"), and
  the scorecard (done, handed back, minutes, accuracy = approvals not reversed later). The one number: human minutes
  per business per month (`/help/minutes`: people's time in the product plus operator handling time, by who and by
  pack, with the two months before). Every step is in the ledger (`spine.help.changed`, `spine.wallet.changed`).
  Price per touch 25 cents by default (`PX_HELP_TOUCH_PRICE_USD_CENTS`), fixed per wallet at each top-up.

- 2026-12-07 — The twin as one connected picture (`spine/twin/graph.py`, `/twin/ontology`, `/twin/customers/{id}`,
  `/twin/deadlines`): the map of what the business is made of and how the parts are linked (checked in tests against the
  real tables and foreign keys), 14 stated effects each tied to the simulation driver it moves (so a cause on the map
  can be tried as a what-if), one customer's whole story across deals, payments, invoices, subscriptions, tickets,
  projects, contracts, obligations, meetings and touches, and every deadline from every department in one list, overdue
  first. Security pass on the public surfaces: every webhook verifies a signature in constant time and refuses when its
  secret is missing; Stripe and Standard Webhooks also check a replay window; OAuth callbacks use single-use state bound
  to user, business and platform (PKCE where offered); outbound fetches go through the SSRF guard. One fix: a malformed
  webhook timestamp is refused instead of crashing the verifier. Test fix: the price-test test no longer depends on a
  lucky split of random business ids. 444 tests.
- 2026-12-07 — Executive layer (`spine/executives.py`, migration 0054, `/ceo/agenda`, `/ceo/agendas`, `/executives`):
  a lead per department (status on_track / needs_attention / blocked from its numbers, briefing, risks, waiting
  decisions, open mistakes, changed conditions, the packs it owns and their levels) and an AI CEO that ranks every
  department's signals into a top-five weekly agenda by severity, waiting time and which of revenue, profit or churn
  it reaches; stored weekly so carry-over is read from records, set from the strategy weekly cycle. All code, no model.
  Also `modules/gtm/economics.py` (`/gtm/economics`): cost to win a customer (blended and paid) and months to earn it
  back, the marketing measure the blueprint grades by and nothing computed before. 437 tests.
- 2026-12-07 — Simulation engine finished, steps 2 to 8 of 8 (`modules/strategy/engine/`). Step 2 `montecarlo.py`:
  the driver tree run forward in at least 10,000 seeded futures (own random stream per quantity), ranges per month,
  goal odds with margins, cash with days-to-get-paid, missing data said not guessed. Step 3 `sensitivity.py`: each
  driver nudged 20% in its good direction, effect against its own margin of error, top 3 real changes. Step 4
  `card.py`: confidence from data quality (weighted by what moves the answer), history and spread, hard floors
  (under 8 weeks of sales: low; under 26: at most medium), result card in plain words with figures from code. Step 5
  `run.py`: three default questions (goal odds from `gtm_goals`, next 3 months, cheapest change = smallest single
  move reaching 80% odds or +10% revenue). Step 6 `backtest.py`: past origins, 50/80% coverage, bias, verdict
  (calibrated, biased, overconfident with a widening factor, underconfident, not_enough_history). Step 7
  `converse.py`: a model reads the question into a `Draft`, code validates it and turns price, hires and ad spend into
  driver changes (guesses named on the card), a reworded card is used only if no figure changed. Step 8
  `seasonality.py`: seasons need two full years, trend needs a clear slope (capped 5% a month); the change detector
  halves the half-life (8 to 4 weeks). Endpoints under `/strategy/engine/` (defaults, run, ask, backtest, shape);
  runs stored in `strategy_simulations` (result.engine = v2). The older 2,000-run `simulation.py` and its
  `/simulate*` endpoints are kept unchanged until the founder decides to retire them. Fix found on the way: a business
  that never won a retainer is no longer blocked for a missing retainer fee. 425 tests.
- 2026-12-07 — The four open questions measured (blueprint §15), `spine/open_questions.py`, migration 0053:
  retention from subscriptions (6 and 12 months, implied monthly churn vs 5%), small-model reliability on money-type
  tasks (cheapest-rung share, cheap-answer failures, own-model scores), village deals paid, and the lawyer's answer per
  country for the professional desk (`desk_country_structures`, staff PUT, flags a country serving work without a
  confirmed structure). Each carries a verdict (`not_enough_data`, `holding`, `failing`). Stage 2 gate now also needs
  the structure confirmed where the desk serves. Staff endpoints `GET /open-questions`, `GET|PUT /desk/country-structures`.
  359 tests.
- 2026-12-06 — Five more packs registered for blueprint jobs that had code but no pack: `strategy.risks`,
  `strategy.demand` (demand check and entry rule), `strategy.scenarios` (new event `strategy.simulation.asked`),
  `people.hiring`, `gtm.experiments`. 82 packs. Blueprint read end to end against the code: connectors, brain, scorecard,
  autonomy ladder, desk, village, billing, region, label, coordinator, own models and the build stages all have code
  and tests; the remaining items are things only real customers, lawyers or providers can supply (see "Four things
  nobody knows yet" in the blueprint).
- 2026-12-06 — Approvals from the founder's pocket (blueprint §9 cockpit: "approvals by push or WhatsApp").
  `spine/founder_channels.py` (+ `_api`), tables `founder_channels` (tenant, RLS) and `founder_prompts` (looked up by code),
  migration 0052. A person adds a WhatsApp number (six-digit code sent, typed back) or a browser push endpoint; each card
  that waits is sent with a code, and a reply `YES CODE` / `NO CODE reason` decides it once, only from the verified
  number, never for money or sign-off cards (those say "open the app"); `STOP` revokes. Push is an empty VAPID-signed
  "look now" (nothing about the card goes through the push service). Capped per person per day, quiet hours respected,
  the assistant's brief can use both channels. Platform WhatsApp webhook `/webhooks/founder/whatsapp` (Meta signature
  checked, handshake supported). All optional: without keys the app and email still work. `safe_fetch.post_public` added.
- 2026-12-06 — Second blueprint pass: gaps found by reading the document against the code. (1) Risk register
  (`modules/strategy/risks.py`, `strategy_risks`, migration 0050): the weekly review keeps every found risk (added, kept,
  closed when no longer true, reopened when it returns), people add/score/own/accept risks (accepted ones return on their
  review date); `GET/POST/PATCH /strategy/risks`. (2) Hiring (`modules/people/hiring.py`, `people_openings`,
  `people_candidates`, migration 0051): openings, a pipeline with a must-have fit count (never auto-rejects), offers that
  always wait for the founder (`people.send_offer`, emailed labelled as AI), a hire by a person that starts onboarding,
  days-to-hire and 90-day retention numbers, erasure of old rejected candidates. (3) Scorecard completed
  (`spine/brain/adaptation.py`): outcome under steady vs shifted conditions, adaptation speed, recovery time, forgetting.
  (4) `platform_numbers` now uses what price-test arms and applied winners really charge (`pricing_test.paid_prices`).
  (5) End-to-end test that a real payment reminder goes out labelled.
- 2026-12-06 — Data region and AI label (blueprint §15 "AI and data rules"). `spine/region.py`: `PX_REGION`,
  `PX_REGION_URLS`, `PX_PROVIDER_REGIONS`; a business's region (`businesses.data_region`, migration 0049) is fixed at
  creation and a business can only be created in its own region's deployment (409 `wrong_region` says where to go);
  the gateway never sends a business's data to a provider not allowed in its region (also for the second-look
  checker) and falls back to the in-region offline answer; `GET /b/{id}/region`. `spine/ai_label.py`: every
  message an agent writes to a person outside the business carries "Written by an AI agent working for …" (email
  html/text plus `X-AI-Generated` header via `queue_email(agent=True)` / `Sender.send(agent_for=)`, WhatsApp nurture,
  public/private inbox replies in a short form); never added twice, not switchable; system documents (invoices,
  payslips, sign-in links) are not labelled; reminders, demand letters, outreach, review asks, pitches, ticket replies,
  investor updates, PO chases and nurture/newsletter sends are. Tests: test_region.py, test_ai_label.py.
- 2026-12-06 — Coordinator and second look (blueprint §7 coordination rules 2 and 4). `spine/coordinator.py`: one message to
  a person at a time; actions that message a person (legal demand 10, payment reminder 20, support reply 30, sales
  outreach 40, review ask 50) are ranked, the higher rank goes first, equal rank goes to the older; the other is held
  behind it (soft violation: never runs alone; reason `coordinator.hold:<id>` on its own card; `approve` refuses until
  the one ahead is decided). Nothing is dropped. Holds end when the one ahead is decided/cancelled/expired/failed, after
  48 h, and any loop is cut at its lowest-ranked member (30-minute sweep); a person written to in the last 24 h gets a
  non-blocking note. `GET /coordinator`. `spine/gateway`: `ModelRequest.second_look` = rules a *different* model checks
  the answer against (never the writer, never the offline stand-in, other provider first); a failed look climbs a rung
  like a failed verifier; no other model or an unreadable answer is reported as skipped, not passed
  (`ModelResult.second_look`). Used on customer support answers and contract obligation extraction. No migration.
- 2026-12-06 — Weekly playbook update for every pack (`spine/playbooks.py`, blueprint §7 "every week: playbooks, instructions,
  routing rules"; registers pack `gtm.learning`, gives `gtm.update_playbook` its executor and undoer). Per business, once
  per ISO week (job idempotency key): read 90 days of each pack's decisions (win = ran as proposed; miss = rejected with
  the founder's reason, edited, undone or failed), keep a lesson only when the same miss is at least 20% of that action,
  happened 2+ times in 2+ weeks and shows in both halves of the window (the test against past cases), version the
  set per pack, and put the whole week on one decision card. A yes ships the lessons to the memory playbook shelf
  (`lessons_for` feeds them into prompts; content generation uses them now), undo restores the version before, a
  rejected set isn't proposed again until it changes. No model needed; wording comes from the founder's own reasons.
  Migration 0048.
- 2026-12-06 — Onboarding import of history (`spine/history_import.py`, blueprint §14 stage 3): CSV of contacts,
  invoices or bills. `preview` validates every row (typed, dated, no future or 25-year-old dates, row-level reasons) and
  writes nothing, with counts, totals and date range; the owner's `commit` runs it as a background job in batches of 100.
  Invoices and bills are booked on their own past dates (receivable and revenue on the issue date, cash on the paid
  date) and recorded in the ledger at those dates (`append(..., dispatch=False)`: recorded, never reacted to), so
  revenue history, forecasts and the prediction model see them; rows on or before a closed month are rejected one by
  one. Customers are never contacted: imported contacts have no consent, open invoices are not chased unless the owner
  chose `chase_open`. Repeatable (stable row keys), and the file's text is deleted when the import ends. The
  onboarding-time measure now includes the import when one was made. Migration 0047.
- 2026-12-06 — Pricing test for our own plans (`spine/billing/pricing_test.py`, blueprint §14 stage 3): staff start a
  test on a paid plan with 2-4 monthly prices (first = today's price); a business that looks at the plan's price
  (`GET /billing/prices`) is put in one arm for good by hash(test, business); businesses already on or paying for the
  plan are never entered. An arm with a `product_id` is what checkout charges and what webhooks recognise; a
  subscription while in a test counts as that arm's conversion at its price. Evaluation = revenue per visitor, compared
  by a seeded Beta simulation (winner needs `min_per_arm` visitors each and 95% chance best); conclude and apply are
  staff steps and never automatic (applied winner becomes the price and product new shoppers see). Migration 0046.
- 2026-12-06 — Stage 6 Scale (blueprint §14): partner pack kit + marketplace (`spine/marketplace/`) and the first
  prediction model. A partner's pack is a manifest, never code: `kit.check` validates key, department, loop,
  playbook, proofs, triggers (registered events and existing actions only, `{field}` templates from the event's own
  fields), country packs (named local professional, compliance rules) and requires tests that fire every trigger.
  Partners sign up (slug), save versions, submit; staff approve; approved versions are immutable. A business owner
  installs a live pack (paid ones only after `confirm_cost`; monthly `platform_charges` once per month), the runtime
  reads each install's new ledger events every 5 minutes and turns fired triggers into decisions through the policy
  engine (`requested_by partner:<key>`), a country pack adds its compliance rules to the calendar (removed on
  uninstall). Partners' own systems (the physical layer) send HMAC-signed signals per install; they are stored with
  the install and enter the ledger as kind and status only. `spine/brain/predict.py`: next month's revenue as a range
  from the growth patterns of businesses that share for learning (never fewer than 5 businesses, never a business's own
  history for itself, skill vs "no change"), `GET /brain/prediction`. Stage 6 gate now reads live partner and country
  packs. Migration 0045.
- 2026-12-06 — Overnight batch queue (`spine/batch.py`, blueprint cost rule 6): `batch.defer` stores model work
  that can wait and names the job that gets the answer; each business's quiet window (01:00-05:00 local by default,
  `settings.ai.batch_window`) sends due items as one provider batch where the provider has batches (Anthropic
  Message Batches via `AnthropicProvider.submit_batch`/`batch_results`, logged at half price through
  `gateway.log_batch`), otherwise one by one through the gateway; answers are kept on the item (structured outputs
  validated) and the named job is queued with `batch_item_id`; a failed item is retried in the next window, then the
  job runs anyway with the error so no flow hangs. `batch.worth_deferring` defers only where it saves money (the
  provider has batches) unless `settings.ai.overnight_batches` says otherwise. First user: the weekly GTM report
  narrative (`gtm.weekly_report_finish`). Migration 0044.
- 2026-12-06 — Network referrals and reputation (`modules/network/referrals.py`): a verified member introduces two
  listed members; the one introduced to answers, and a yes opens a one-option shortlist so a deal room starts from
  the named introduction; a paid village deal between them converts the referral and tells the referrer (nothing
  else about the deal is shared); reputation per member read from records only (paid deals, rating, disputes,
  introductions made and converted, 0-100 score). `village_referrals` has no `business_id` (three businesses read
  it, like `village_deal_states`). Pack `network.referrals`. Migration 0043. This closes item 6 (missing packs per
  module).
- 2026-12-06 — Strategy packs (`modules/strategy/steering.py`, `steering_api.py`): a price suggestion read from
  closed deals (raise when the win rate is high and the dearest deals win as often; lower or repackage when losses
  name price; wait under 8 deals); price tests that split new proposals for one price-book line by deal, decided by
  revenue per closed deal once both sides have enough, with a winning price proposed as `strategy.change_price`
  (asks first, undo restores the old price); sales proposals now take their price from a running test; quarterly
  board pack (three numbers, forecast against actual, month reports, objectives, top risks, sales scorecard,
  decisions waiting), built once per quarter by the weekly cycle and sent to `strategy.board_emails` only through
  `strategy.send_board_pack`. Packs `strategy.pricing`, `strategy.board`. Migration 0042.
- 2026-12-06 — Sales packs (`modules/gtm/sales.py`, `sales_api.py`): lead research cards built in code from our
  own records plus the company homepage's title and description (fetched through `safe_fetch`), each fact with its
  source, and fit scored against the ideal customer with reasons; personal first emails from the card (asks first,
  one-click unsubscribe, never to opted-out, bounced, erased or recently emailed people), which gives
  `gtm.send_outreach` its executor; meeting briefs when a meeting with a contact is booked and each morning for the
  next day (research, open deals, unpaid invoices, open tickets, last notes); notes read for action items, each a
  reminder, the first setting the deal's next step; daily pipeline hygiene (stuck, no next step, close date passed,
  no value) kept until fixed; proposals written on a finance quote with the price book and an owner-only discount
  above the limit; price guide by price band; scorecard (win rate, days lead to deal, loss reasons); partners with
  codes, and commission booked as a bill with payment proposed when their deal is won. Packs `gtm.lead_research`,
  `gtm.outreach`, `gtm.meetings`, `gtm.pipeline`, `gtm.proposals`, `gtm.partners`. Migration 0041.
- 2026-12-06 — GTM packs (`modules/gtm/reputation.py`, `media.py`, `reputation_api.py`): press list with beats,
  each story matched to fitting journalists with one personal pitch each (asks first, at most monthly per journalist),
  coverage logged with a tracking source so its enquiries are counted; founder bios and talks with call-for-papers
  reminders and accepted talks on the calendar; reviews brought in once each with a drafted public reply (asks first),
  low scores tell the founder, happy customers asked for a review after a finished project at most once a quarter,
  90-day review score; hourly crisis watch (unhappy reviews, tickets, mentions against the usual day) opens an
  incident, tells the founder and proposes pausing posting on every account; podcast episodes with notes and chapters
  from the transcript in code, published by decision to an RSS feed; events and webinars with public consented
  sign-up, day-before reminders, attendance moving attendees forward and the recording to those who missed it;
  weekly search/AI visibility audit with fix list, plus public sitemap, robots (welcomes AI crawlers), llms.txt and
  Organization data; style guide rendered from the approved brand book. Packs `gtm.pr`, `gtm.reviews`, `gtm.safety`,
  `gtm.speaking`, `gtm.podcast`, `gtm.events`, `gtm.visibility`, `gtm.style_guide`. Migration 0040.
- 2026-12-06 — Admin packs (`modules/legal/admin.py`): spare seats found a month before a tool renews (paid seats
  against people with a granted account) become a task with the saving, and the new count and saving are recorded;
  purchase requests need two quotes above a threshold, the cheapest is picked, approval books the bill through
  payables and adds software/devices to the asset register; trips approved with a budget, put on the calendar, and
  closed a week after against that person's travel claims; documents filed by their words with retention, once per
  fingerprint, searchable, flagged when retention runs out; weekly full backups (the export archive) read back and
  checked, last eight kept, a failed check opens an incident. Packs `admin.subscriptions`, `admin.procurement`,
  `admin.travel`, `admin.records`. Also registry entries for 13 action packs that had none (`admin.tasks`,
  `legal.tasks`, `legal.collections`, `people.leave`, `gtm.ads`, `gtm.brand`, `gtm.campaigns`, `gtm.inbox`,
  `gtm.landing`, `gtm.newsletter`, `network.handshake`, `spine.browser`, `spine.calendar`). Still without an
  executor: `gtm.send_outreach`, `gtm.update_playbook`; nothing yet proposes `gtm.pause_account`.
- 2026-12-06 — Legal packs (`modules/legal/drafting.py`). Clause library (preferred and acceptable wordings) pulled
  into templates with `{{clause:key}}`; every contract version kept, the other side's redline diffed line by line and
  each library clause judged kept / acceptable / flagged / removed; accepting a version makes it the text. Built-in
  e-signature as the free default: SHA-256 fingerprint, sending asks first, each signer types their name and agrees
  on a signed link, audit trail (name, time, address, fingerprint), everyone signed puts the contract in force and
  closes the signing task (`service.mark_signed`). IP register with renewal tasks 90 days ahead and lapses. Privacy
  policy, terms and cookie notice written from the business's facts and connected tools (sub-processors), versioned
  and served publicly. Packs `legal.contracts`, `legal.esign`, `legal.ip`, `legal.privacy`.
- 2026-12-06 — Product reliability (`modules/product/reliability.py`). Monitors fetched every few minutes through
  the public-only fetcher (a periodic job); two failures mark one down, open an incident and notify, the first
  success marks it up with minutes down; 30-day uptime. Bugs get a severity (guessed from the words and requesters,
  editable) and a fix-by date, are flagged when late, and timed when shipped in a release. Product analytics on a
  rotatable per-business ingest key, user ids hashed on arrival, props limited to plain values; daily/weekly/monthly
  actives, the business's funnel and fourth-week retention by sign-up week, weekly snapshot. Packs
  `product.monitoring`, `product.bugs`, `product.analytics`; `days_request_to_release` in the cockpit numbers.
- 2026-12-06 — Delivery packs (`modules/ops/delivery.py`). Quality checklist per business; with the gate on a
  milestone can't be delivered until a check passes, and a failed check sends the work back as rework. Time entries
  per person or contractor; weekly capacity (hours less approved leave) against planned hours, over-booking flagged.
  Margin per job when a project finishes: invoiced revenue for the deal, less time at each person's cost rate,
  purchase orders and project bills; on time and rework recorded. Vendors and purchase orders (sending asks first,
  late orders chased once, delivered books the bill and proposes payment). Packs `ops.quality`, `ops.capacity`,
  `ops.vendors`.
- 2026-12-06 — Customer success (`modules/ops/success.py`). Daily health score per paying customer from the
  records (unpaid invoices, unhappy tickets, problems, satisfaction, a project on hold, failed subscription payment,
  falling usage, silence), reasons kept; red opens a person-only save task, back to green counts as saved, a
  cancelled subscription or lost renewal counts as churned (subscriptions now emit `finance.subscription.changed`).
  Renewal quotes 60 days before non-auto-renewing customer contracts end, with upsell evidence (usage over included
  units two months running, or healthy); accepting renews the contract for the same term. Customer onboarding plan
  on a won deal, kickoff and first result ticked from the records. Weekly help-article gaps from questions answered
  by hand, closed by a published article covering the topic. Packs `success.health`, `success.renewals`,
  `success.onboarding`, `success.knowledge`.
- 2026-12-06 — Finance packs. `selling.py`: quotes with a signed accept/decline link (accepting drafts the invoice
  and proposes sending it; unanswered quotes expire), credit notes (settle the open balance first, the rest becomes
  a refund bill through payables; tax comes off tax payable), usage meters and idempotent usage records billed on
  the 1st beyond included units. `planning.py`: 13-week cash forecast (open invoices shifted by how late customers
  usually pay, bills, payroll, usual unbilled spend), weekly snapshots checked four weeks later for forecast error,
  low-cash warning; budgets with variance from the books; management report on month close (P&L, previous month,
  balance sheet, runway, receivables by age, variance) filed into the data room; investor update drafted from it,
  sending asks first; data room folders shared by expiring, revocable links with every view logged. Packs
  `finance.quotes`, `finance.credits`, `finance.usage`, `finance.forecast`, `finance.reports`, `finance.investors`.
- 2026-12-06 — People packs (`modules/people/hr.py`): onboarding and offboarding checklists started by hiring and
  by a last day, with steps the records tick themselves (accounts set up or removed, policies acknowledged, final
  pay made); probation reviews at 90 days and review cycles on chosen months (done needs the manager's rating);
  required courses enrolled automatically; policies acknowledged per version (a new version asks again); expense
  claims (out-of-pocket becomes a bill paid through payables, company-card spend booked straight away, marked paid
  when the money goes out); contractor invoices by amount or hours into bills. Packs `people.onboarding`,
  `people.offboarding`, `people.reviews`, `people.learning`, `people.claims`, `people.contractors`. Shared
  `books.open_day` books into the first open day after a closed month.
- 2026-12-06 — Tax and compliance as its own department (`modules/compliance/`, packs `compliance.calendar` and
  `compliance.audit`). Starter country calendars as data (India: GSTR-1/3B, TDS deposit and returns, PF/ESI,
  Form 16, company ITR, AOC-4, MGT-7; UK: VAT, PAYE, P60, confirmation statement, accounts, CT600; US: 941,
  estimated tax, W-2/1099, 1120), marked as starters a professional confirms; businesses add their own rules and
  turn off ones that don't apply; licences and registrations with renewal dates. Items within their lead time
  become person-only tasks with reminders; done records the reference (a renewed licence gets its new expiry);
  past due becomes missed and goes to the incident register. Audit bundles (journal, invoices, bills, bank lines,
  filings, approvals as CSVs in a zip) on request and yearly once the books are closed.
- 2026-12-06 — Bank feeds, bank matching and the month-end close (blueprint §6, §9, §13; `modules/finance/bank.py`,
  pack `finance.books`). Read-only: the free default is the bank's own CSV or OFX export (deduplicated per line);
  licensed data providers plug in as feeds. Matching is code: money in by invoice number, a single exact open
  invoice, or a payment already recorded (a card payout); money out by a single exact bill. Certain lines match at
  once, the rest get suggestions; a person can match, put a line to an account, or set it aside. Bank-found
  payments are booked on the bank's date. The close checks every line matched and the books equal the bank's own
  balance, then is a decision (undo reopens); a closed month takes no more entries (`fin_settings.locked_through`),
  later entries go to the first open day. The daily cycle syncs, matches, and proposes last month's close once
  ready. Also fixed: stage gate 1 named packs that don't exist.
- 2026-12-06 — Open agent standards (blueprint §9): A2A and AP2-style mandates. Each listed village member
  publishes an A2A agent card (`/a2a/{member}/.well-known/agent-card.json`) and a JSON-RPC endpoint
  (`message/send`, `tasks/get`, `tasks/cancel`): inbound text is information, offers only as a structured form,
  market hours respected, 50 new conversations a day per member. Replies and outbound messages to other agents are
  decisions (always ask first: a message can't be unsent), carry an AI label, are checked against the never-share
  list, and include the business's signed intent mandate. `spine/mandates.py`: each business gets an Ed25519
  key (private half in the vault, public JWKS published); founders sign the village mandate as an intent mandate;
  every approved money-moving action gets a signed cart mandate (payee, amount, who approved) handed to its
  executor; anyone can verify at `/api/v1/public/mandates/verify`; withdrawn or replaced mandates stop verifying.
  Signing is serialized per business (found a race creating the first key under concurrent payments).
- 2026-12-06 — Our own small models (blueprint §8 stage B, §14 stage 4; `spine/gateway/own_models.py`). A model
  call becomes a training example when the work it fed was approved without edits and done (call and decision share
  the task id), only from businesses that said yes (`/learning`), with names, emails, phones, links and long numbers
  stripped. Staff (`/api/v1/platform/models`) see readiness per task type (`PX_OWN_MODEL_MIN_EXAMPLES`), build a
  chat-format JSONL training set with a holdout, register a model trained outside, check it against the holdout
  (job), and promote it only above `PX_OWN_MODEL_PASS_RATE`. The gateway puts a live own model in front of the
  rented rungs for its task type (rung `own`); the verifier still climbs on a failed check; hard jobs and
  businesses with their own models are untouched. Stage gate 4 counts live task types.
- 2026-12-06 — The build sequence's seven gates and the platform's numbers (blueprint §12, §13, §14), staff only
  at `/api/v1/platform`. `spine/stages.py` reads each gate from the records: stage 0 the practice gate; 1 the
  content, sponsor and billing loops closed with memory of cases and playbook updates; 2 every loop closed, tax and
  legal professionals on the desk, weekly review, public dashboard, forecasts; 3 ten outside businesses onboarded
  (app connected and rules set) in under an hour, after an outside security audit; 4 own models for three task
  types; 5 verified village members and paid deals; 6 partner and country packs. The current stage is the first
  gate not passed. Company Zero (a platform fact staff set) gets its pass mark: three profitable months from the
  books, founder minutes under 20 a day, every loop closed, no rescues. `spine/platform_numbers.py`: revenue
  (subscriptions plus desk, village and success-share fees), compute, margin, churn, unit economics per plan
  against the 20% rule.
- 2026-12-06 — The incident register and the weekly review (blueprint §7, §14, §15). `spine/incidents.py` writes
  every mistake once from the records (failed or undone actions, missed tax filings and obligations, background
  work that gave up) with a weight (a money/one-way action failing counts fully), drops that action type a level
  at once, and tells the founder. People can report one by hand and mark it a rescue (they finished the work
  themselves). Closing records cause and fix; with `mistakes_become_posts` on, the write-up becomes a draft post.
  `spine/brain/review.py` stores one review per week (three numbers and inputs, scorecard, ten costliest tasks,
  every incident, forecasts against actuals); the daily cycle sweeps, the Monday cycle holds the review.
- 2026-12-06 — The success share and the weekly cost review (blueprint §8 and §12). Money collected through a
  payment link on the platform (not payments entered by hand) carries a small share (`PX_SUCCESS_SHARE_BPS`, zero
  unless set) with a monthly cap per currency, recorded in `platform_charges`. `/usage` now shows, for the ten
  costliest task types, which rungs answer them, how often a cheaper rung failed its check, and a computed
  suggestion for pushing each down a rung.
- 2026-12-06 — The public dashboard (`spine/dashboard.py`, blueprint §13, Company Zero): six numbers computed from
  the records — revenue, profit, subscriber churn, founder minutes per day, compute cost per day, and the share of
  agent actions approved without edits. Off until the owner publishes it at an address
  (`/public-dashboard`; read at `/api/v1/public/dashboards/{slug}`). Founder minutes are measured: every
  business request counts active time when it comes within 5 minutes of the last (`founder_activity`); a
  background refresh sends `X-PX-Background: 1` to stay out of the count.
- 2026-12-06 — The browser agent (`spine/browser/`, blueprint §6 and §9) for websites with no connector. A script
  is fixed, reviewed steps (go to, fill, click, select, wait, read, expect, screenshot) on a list of allowed https
  sites; landing anywhere else, or on a private network, stops the run. Sign-in details live in the vault, are filled
  at the moment of use, and are never logged or returned (each borrow recorded). Read-only scripts run as
  `spine.browser.read` (can earn its way to running alone); anything else is `spine.browser.submit`, a one-way
  door. The run is done only when its `expect` steps see the right text; read text is kept as data, never acted
  on. Playwright drives Chromium where installed (`uv pip install playwright && playwright install chromium`);
  without it a run fails with that message.
- 2026-12-06 — Two-person approval for large sums (blueprint §15, moving money): the founder sets a line
  (`second_approval_over_minor` on `/policy`; it needs a second member who can approve). Money-moving cards above it
  wait after the first yes; the same person can't give the second, and the second confirms the exact terms or
  rejects them. Cards show who gave the first approval and when.
- 2026-12-06 — Tracing (`spine/tracing.py`, blueprint §9): inside a job, every ledger event and decision card now
  carries the job's id, as model calls already did, so one task is rebuilt as an ordered trace from the permanent
  records (`/traces`, `/traces/{id}`: model steps with rung, tokens, cost and time; events; cards with their policy
  reasons). Any logged model step replays through the gateway with the cache off and is compared with the original
  (`/traces/calls/{id}/replay`). Optional export to a self-hosted Langfuse every 5 minutes (`PX_LANGFUSE_HOST`,
  keys): names, models, tokens, cost and timing only, unless `PX_LANGFUSE_SEND_PROMPTS` allows prompts and answers.
- 2026-12-06 — Packs and the twelve loops (`spine/packs/`, blueprint §4 and §5). Thirteen packs, one or more per
  loop, each with its seven parts: playbook, tools, policy (its action types and their earned levels), a verifier
  (proofs read from the ledger: claimed work against proven outcomes, the gap is "marked done" that isn't), memory,
  the professional it calls, and a version with its change log and the tests it ships with. `/loops` checks each
  of the twelve loops from one business's records: it starts by itself (a schedule, job, or an event some
  department subscribes to), ends in a measured outcome, the outcome is in the ledger, and the result changed the
  next run. `/packs` shows each pack and its stage (draft, supervised, trusted). The daily cycle now ships pack
  versions: a new version drops its actions one level until they earn it back. Fixes found on the way: the worker
  never loaded the brain's schedules (forecast checks, change detector) — now loaded, with a test that every
  scheduled job is; and memory used two shelf names ("case"/"cases"), so rejected-card lessons weren't recalled.
- 2026-12-06 — The agentic village (`modules/network/village*.py`, blueprint §11). Members publish a public card
  (sells, needs, regions, market hours) and a private mandate (topics, sell floor, buy ceiling, longest job, words
  never to share, outreach per day). Only businesses staff verified from their registration list, search or talk.
  The matching engine shortlists up to five and shows them in random order; it recommends one (by code: fit and
  paid-deal reputation) only when there are at least three to compare. Deals start only from a shortlist. Deal rooms
  keep a copy on each side (sealed rooms hold; only the deal's state is shared); every agent message is labelled,
  and text from the other side is marked as information. Offers are forms (price, scope, deliverables, dates,
  expiry), checked against the mandate on both sides; a new offer counters the last. Agreeing binds nothing: both
  founders get a sign card (`network.sign_village_deal`, a one-way door) and the deal is on only when both signed
  (one lock on the shared state, so signatures can't race); the buyer gets the seller as a supplier. The seller
  confirms payment; only paid deals count for reputation and the success fee (`PX_VILLAGE_FEE_BPS`, zero unless
  set, in the deal's currency in `platform_charges`). Ratings close each side's loop. Disputes freeze both sides;
  a staff mediator reads both records and decides. Messages outside the receiver's market hours wait for the
  window. `PX_VILLAGE_OPEN_MIN_MEMBERS` keeps it shut until enough members join (0 while building).
- 2026-12-06 — The professional handshake, finished (`spine/desk/`, blueprint §10): the founder's rules now send a
  held action to the desk by themselves when it needs a licence, its amount passes a line, or the agent's
  confidence is low; the founder can withdraw the request and decide alone. A professional may quote their own fee,
  and nothing starts until the founder accepts it. A missed response time sends the case back to the queue and
  counts against the professional. Tier 2 (managed) is an engagement: the professional owns a pack's sign-off and
  new cases of their kind go straight to them until either side ends it. Under tiers 2 and 3 they can propose
  actions of their own modules, which arrive signed and still pass the policy engine. Step 6 stores proof: once a
  signed action runs, its result is kept on the case. The platform's own fee per tier (`PX_DESK_FEE_*`, zero unless
  set) is confirmed before sending and recorded once in `platform_charges`, apart from the professional's fee.
- 2026-11-29 — Connectors for every tool (`spine/apps/`, list in `docs/CONNECTORS.md`): 294 tools across 35
  departments. Three engines instead of hundreds of hand-written clients: an MCP client (`mcp.py`: Streamable HTTP,
  sessions, tools/list and tools/call, sign-in discovered from the server with dynamic client registration, PKCE and
  resource indicators, so most MCP servers need no app application); an OpenAPI engine (`openapi.py`: every
  operation of a described API becomes a tool); and an `api_request` tool on every OAuth or keyed app's own API
  (`dynamic.py`, with each API's auth style). Reads run at once; anything that changes data needs write access and
  becomes a decision card. Tools without an API go through a hub's MCP server (Zapier, Make, Pipedream, n8n).
  "Any MCP server" and "any API" cover the rest. Addresses typed in by a business go through a guarded client
  (`net.py`: https only, no private or metadata addresses). Not done: the old HTTP+SSE MCP transport; the provider
  app registrations and real-account checks (the founder will do them).
- 2026-11-29 — The founder's ruling: the nine design laws govern the released product, not the build. `CLAUDE.md`
  and `docs/LAUNCH.md` now say so (the launch page is a draft to finalise at release, not a build gate; its test is
  gone). Product behaviour that follows the laws (public words wait for a person, the cockpit's three numbers and
  inputs, the cost rule) stays.
- 2026-11-29 — Held to the nine design laws (blueprint section 2). Law 2 had a hole: public statements (posts,
  public replies, newsletters, landing pages, the website) could run alone once autonomy was earned in "auto" or
  "approve new" mode. The policy engine now caps every public action at ask-first unless a person approved the exact
  words (`content_approved`). Laws 3, 4 and 9: the cockpit leads with `three_numbers` (revenue, profit, churn) and
  `inputs` (loops closed, cost per closed loop, founder override rate, AI cost against the 20%-of-price rule); the
  coach says when the rule is broken. Law 1: `docs/LAUNCH.md` (announcement, ten sceptical questions, what isn't
  promised). The laws are in `CLAUDE.md` for every agent, and `tests/test_design_laws.py` checks the ones software
  can hold.
- 2026-11-29 — Three ways to get anything done, and websites. **Ways** (`spine/ways.py`, `GET /ways`, `PUT
  /money-style`): 12 jobs (logo, brand kit, website, landing page, content, ads, legal pages, contracts, bookkeeping,
  tax, payroll, support), each with a free way (always the default), an advanced way (the hard-jobs model, cost range
  shown) and a human way (the desk) where they exist. Paid ways start only when the founder confirms the top of the
  estimate (`confirm_cost`); the money style (save, the default / balanced / best) only changes what is suggested,
  humans are never suggested unasked, and nothing is upsold. **Logos** (`/gtm/logos`): four free styles drawn in code;
  an advanced one by the strongest model, cleaned (`spine/safe_design.py`: SVG and CSS can't run, load or link out).
  **Websites** (`modules/product/website.py`, `/product/sites`, migration 0020): free = four themes with pages
  written by code from the brand book; advanced = the strongest model writes structured sections and cleaned CSS
  after a cost yes; agency = a desk request (kind `web`, tier 3). Publishing is a decision card with undo; visitors
  see the approved copy at `/s/{slug}` while drafts change; a contact form (token, honeypot, timing) makes leads and
  tells the owner. **Domains**: bring any domain (never resold or marked up): a TXT record proves ownership, a CNAME to
  `sites_cname_target` points it; verified through DNS-over-HTTPS; `GET /api/v1/public/sites/tls-allowed` answers the
  web server's on-demand HTTPS check; requests on a verified domain are served the site by `CustomDomainMiddleware`.
- 2026-11-29 — The practice company (`spine/practice.py`). A business in practice mode gets one of MORPHEUS's four
  failure levels (`PUT /practice`, 5/8/15/30%, seeded so runs repeat): the mail server and the model host go down at
  that rate (the gateway climbs a rung; mail jobs retry), and the data is broken once (contacts without email, open
  deals without value, late-paying invoices). Real businesses are never touched. `GET /practice/gate` reads the stage
  0 gate from the records: every action logged, sorted into a level (also enforced by the database), recorded when
  run, no one-way door without a person's yes, every reversible action undoable, and dead jobs listed.
- 2026-11-29 — Step and money limit on every task, and the coach. The job worker marks each job as the current task
  (`kernel/tasks.py`); the gateway counts every model call made under it and, past `llm_task_max_steps` (30) or
  `llm_task_max_usd` ($0.50), stops it with `TaskLimitReached` and asks the founder once. The coach
  (`spine/brain/coach.py`, Mondays, `GET /brain/coach`) writes the week from records: best and weakest department,
  score changes, condition shifts, forecasts that came true or missed, and the founder's own rejection reasons, with
  a plain "what it means". (Rejections already became memory cases.)
- 2026-11-29 — Blueprint gaps closed (checked against Project-X-Master-Blueprint.pdf, 10 Nov 2026):
  **One-step export** (`GET /export`, owner): a zip of every row the business has, ledger included, secrets left out
  on purpose. **Change detector** (`spine/brain/detector.py`, daily, code only): enquiries and deals won (Poisson
  tail), days to get paid and weekly costs (robust z), email clicks (two-proportion z), forecast misses; a shift puts
  the department in careful mode (autonomy one level down via `degraded_modules`), tells the founder in plain words,
  and replans; it is said once, and lifts only when the founder marks it reviewed. The simulation drivers remember
  half as long while conditions are changed. **Forecast and check** (`spine/brain/forecasts.py`): a proposal's
  forecast (metric, expected or % change, days, confidence) is registered when the action runs, checked from the
  departments' numbers when due, hit or miss, misses saved as memory cases, calibration by confidence
  (`/brain/forecasts`). **Scorekeeper** (`/brain/scorecard`): per department per week, 0.5 x (1 - failures) + 0.25 x
  money + 0.25 x throughput, with override rate, cost per closed loop, gap to perfect and stability. **Professional
  desk** (`spine/desk/`, tiers review/managed/takeover): the seven-step handshake; professionals apply with a licence,
  staff verify, they see kind/tier/country only until they accept, every note logged, sign-off with name and licence
  number, edits become memory cases, businesses rate them; owners can require a signature before chosen actions
  (e.g. `finance.file_tax`) are approved. **Demand check and entry rule** (`/strategy/demand-checks`,
  `/strategy/entry`): a landing page's sign-ups plus logged conversations against targets and a deadline; admitted
  when earning in the last 90 days or a check passed. Migration 0019. Not built yet from the blueprint: the coach's
  weekly note, one-tap rejection reasons as memory, step and money limits per task, the practice company with
  injected failures, the village's member cards / mandates / market hours / matching, the professional fee.
- 2026-11-29 — GTM powers and apps. **Powers** (`modules/gtm/powers.py`, `GET/PATCH /gtm/powers[/{key}]`): the
  department's 14 parts (goals, content, publishing, ads, CRM and pipeline for business development, sequences,
  newsletter, inbox, community, growth, payments, reports, experiments, consent) each with on/off, typed settings
  (validated together, so a bad value changes nothing), and what it needs connected with the endpoint that connects
  or changes each tool. Off really stops the work: daily planning, newsletter, ads, sequences, feed imports, weekly
  report, experiments, publishing (posts stay queued) and inbox auto-replies are gated. **Apps** (`spine/apps/`,
  `/apps`, migration 0018): 60 tools companies use (Drive, Docs, Sheets, Gmail, OneDrive, SharePoint, Outlook,
  Dropbox, Box, Notion, Confluence, Airtable, Slack, Teams, Zoom, Calendly, HubSpot, Salesforce, Pipedrive, Zoho,
  Asana, Jira, Linear, Trello, ClickUp, monday, GitHub, QuickBooks, Xero, Mailchimp, Typeform, Docusign, Figma,
  Canva, Intercom, Zendesk, Shopify, WordPress and more). One-click OAuth (PKCE where supported, one callback
  `/oauth/apps/callback`) through the platform's OAuth app or the business's own (`PUT /apps/oauth-clients/{p}`);
  keys apps use a short form. Tokens in the vault, refreshed before expiry, "reconnect" status when revoked; the
  ledger records connections and use, never accounts or content. The AI has 19 real actions over 11 apps (search and
  read files, email, pages, sheets, channels, contacts, issues); writes (Slack post) become decision cards that
  always ask first; per-connection AI access off / read / write; `POST /apps/search` searches everything at once and
  the assistant has a `look_up` step. Provider OAuth endpoints are from their docs, not yet tried with real accounts.
- 2026-11-29 — Fixed a race in product: two similar requests arriving together became two roadmap items. Writing now
  holds a lock per business and kind and re-matches if an item appeared meanwhile.
- 2026-11-29 — Simulation engine, step 1 of 8: drivers (`modules/strategy/engine/`). `read.py` copies one
  business's records (inside its tenant session) into plain dated records with no personal data; `drivers.py` fits
  every driver as known on a given day, so a later backtest can stand at any past week without seeing the future.
  Rates are Beta from Beta(1/2, 1/2); weekly counts are Gamma-Poisson with negative-binomial spread when weeks swing;
  amounts and durations are robust lognormal (one huge deal can't move the typical one), resampled from 12 data
  points up; costs are normal by 30-day period. Recent data counts more (half-life 8 weeks, adjustable for the
  change detector). Each driver has a quality score (volume, span, recency, long silences) and a status (measured,
  thin, missing); missing drivers have no distribution, so nothing is invented. Read-only `GET /strategy/drivers`.
  NumPy added. Waiting for approval before step 2 (Monte Carlo for the revenue goal).
- 2026-11-29 — One way out for a business's email (`spine/integrations/mailing.py`). A founder's own mail server now
  carries everything sent on their behalf, not only queued mail: calendar invitations (the invitation also names
  their address as organiser), the assistant's briefs and nudges, sequence steps and newsletters. Their own "send as"
  name wins; otherwise the business name is used, with line breaks stripped. A test fails if any code calls
  `mailer.send` around the shared sender.
- 2026-11-28 — Simulation (base, to be tuned): `modules/strategy/simulation.py`. Calibrates from every department
  (won deals in 90 days → Poisson rate and lognormal size; open pipeline with stage odds and expected close; MRR and
  a Beta-prior churn rate; collection rate from invoice history; payroll, software and other costs with their wobble;
  cash and receivables), applies a scenario (price with a stated elasticity, deal flow, churn, hires with sales ramp,
  marketing with square-root diminishing returns, cost cuts, cash injection), runs 2,000 seeded futures month by month,
  and returns p10/p50/p90 per month, goal probabilities (total revenue, monthly revenue, MRR, cash floor), chance and
  timing of running out of cash, scenario next to baseline, and every assumption with its source. Plain questions
  (`POST /strategy/simulate/ask`) are turned into settings by an open model or an offline parser; the answer is written
  by code. Runs are stored. Parameters to decide together: price elasticity (-0.5), marketing return per 100k (0.5
  deals), salesperson ramp (3 months, 1 deal/month), collection delay (1 month). Migration `0017`. 175 backend tests.

- 2026-11-28 — Own keys or ours, for every tool (`spine/integrations`). A catalog of tools (Stripe, Razorpay, SMTP,
  open-model server, Claude) with their fields; per business: own keys (validated, tested with a live call, sealed in
  the vault, only last four shown), the platform's, or off; `resolve()` is the one call every department uses.
  Stripe: own keys, or "ours" through Stripe Connect (Express account per business, onboarding link, money lands in the
  founder's account, optional platform fee, events routed by account id). Invoices and reminders carry a lasting pay
  link (HMAC-signed; opens a fresh Checkout for what is still owed); plans with subscribe links; Stripe events
  (checkout, invoice.paid, subscription changes, refunds, account.updated) are verified and booked, a link payment is
  applied to its own invoice. A business's own model server and Claude key replace the platform's for that business
  only (Claude still only for hard jobs); its own SMTP sends its mail. Migration `0016`. 170 backend tests.

- 2026-11-28 — Departments part 6: Strategy and Network. Strategy (`modules/strategy`): a company overview from every
  department's `numbers`, objectives measured on those numbers (met as soon as reached, missed only after the due
  date), cross-department risk rules in plain code (runway, cash against payroll, overdue receivables, late replies,
  late delivery, unsigned contracts, waiting account changes), and a weekly review that announces new risks
  (`strategy.risk.raised`). Network (`modules/network`): partners with stay-in-touch reminders, and handshake:
  one-time codes link two businesses' assistants, each side grants scopes (only `availability` today), meeting
  requests find the first common free slot from both calendars, the other business approves, the meeting is booked on
  both (checked on both first, so never half-booked), and a request beyond the grant is refused and reported. Map of
  all handoffs in `docs/architecture.md`. Migration `0015`. 164 backend tests. Still to build: contact platforms
  (WhatsApp, Gmail, Outlook) as a shared layer, and the screens.

- 2026-11-28 — Departments part 5: Product (`modules/product`). Feature and bug tickets from Operations are matched to
  an open roadmap item or become a new one titled from the customer's own words (a model's match is used only if the
  id is real); rank = (askers × 10 + their value / 1,000) / effort. Specs are the hard job: `hard=True`, so they use the
  hard-jobs model (Claude) and nothing else here does. A release marks items shipped; Operations drafts an "it's live"
  reply to every ticket that asked, and GTM drafts an announcement for the connected channels (through its normal
  review and approval). Migration `0014`. 161 backend tests.

- 2026-11-28 — Departments part 4: Legal and admin (`modules/legal`). Won deal → service agreement drafted from the
  template with the deal's facts; signing is a manual task, and once signed its notice and end dates become reminders.
  Hired → employment agreement and NDA drafted, and a set-up task for every standard account; leaving → a removal
  task for every access held and a prompt to reassign anything they owned. Escalated invoice → a formal demand drafted
  (sending waits for a person). Daily: software, domains and certificates are announced to Finance before renewal
  (Finance books the bill and proposes paying it, once per renewal), contracts roll over or expire, and each quarter a
  person reviews access. Uploaded contracts: obligations kept only when quoted from the contract and still ahead.
  Migration `0013`. 159 backend tests. Note: `test_connect_flow_stores_tokens_in_the_vault` failed once in a full run
  and passed in four reruns; not yet explained.

- 2026-11-28 — Departments part 3: People (`modules/people`). Hiring sets first-day and probation reminders and
  announces `people.employee.hired` (Legal and Admin react); a last day announces leaving; the daily round moves
  people to active or left. Leave counts working days and is checked by code against the yearly allowance and team
  cover; broken rules show on the approval card (policy engine now always lists violations). Payroll on the payroll
  day: pro rata by calendar days, unpaid leave by working days, one configurable withholding rate, all integers; a
  person approves; Finance books salaries, withholding and the net liability and proposes the payment (money out
  waits again); when Finance pays, People emails payslips. Migration `0012`. 154 backend tests.

- 2026-11-28 — Departments part 2: Operations (`modules/ops`). Won deal → delivery project from a plan (deal
  attributes can carry tasks and `billing: milestones`; milestone shares sum exactly to the deal value) and a kickoff
  call booked in the first free slot (invite on a decision card). Completing a billable milestone hands it to Finance,
  which invoices it. Tickets: an open model sorts kind, priority and sentiment (SLA from priority, watched every 15
  minutes); replies only from a published help article and only when the quoted sentence is really in it; feature
  requests and bugs go to Product; when Product ships an item, everyone who asked gets a drafted "it's live" reply.
  Long-unpaid invoice → that customer's projects go on hold. Contact erasure (GTM) clears ticket text through the bus.
  Fixed: invoice numbers are allocated under a row lock. Migration `0011`. 151 backend tests.

- 2026-11-28 — Departments that work together, part 1: the bus and Finance. `spine/bus.py`: departments subscribe to
  ledger event types; appending an event queues one delivery per subscriber in the same transaction (exactly once,
  linked back through correlation/causation, chains capped at 40), and every handoff is logged in
  `department_handoffs`. Finance module (`modules/finance`): chart of accounts and balanced double-entry journal
  (idempotent per source), invoices with integer tax maths, P&L, balance sheet and runway from journal lines only.
  It reacts on its own: won deal → invoice drafted and proposed; payment recorded → matched to the oldest open invoice
  (remainder booked as a cash sale); billable milestone, approved payroll and subscription renewals → bills. Daily:
  overdue invoices get one reminder per step, are handed to Legal after 30 days, and a closed tax period becomes a
  manual filing task and then a payment proposal. Money out and tax filing always wait for a person. Migration `0010`.
  146 backend tests. Department plan (17 blueprint modules grouped): GTM (brand, content, marketing, PR, sales),
  Operations (support, delivery), Finance (billing, accounting, tax), People (payroll, HR), Legal and admin (contracts,
  IT, security), Product, Strategy (steering, network, handshake); contact platforms (WhatsApp, Gmail, Outlook) as a
  shared layer.

- 2026-11-28 — Our own memory, an always-on assistant, and open models first. Context store (`spine.context`):
  preferences, people, facts, routines and promises in PostgreSQL with full history (a change supersedes, never
  overwrites; forgetting wipes every version), visible and editable at `/context`. Every assistant message is learned
  from in the background by an open model; code keeps a note only if the person's own words are quoted as evidence
  and it isn't a secret; promises become follow-up reminders. Prompts get pinned notes plus the most relevant, bounded.
  Always on: per-person settings (brief time, days, quiet hours, channels, nudge cap); the assistant plans its own
  wakeups (morning brief, 30 minutes before meetings, midday, end of day, and right after a calendar sync changes busy
  time), computes signals from records (clashes, unapproved invites for meetings within a day, overdue reminders,
  promises, waiting decisions), says each once, stays quiet otherwise without calling a model, and delivers in-app and
  by email (other channels register a deliverer). An open model may smooth the wording only if every time and number
  is unchanged. Gateway: a `hard` rung for Claude; Anthropic models are refused for any job not marked hard.
  Migration `0009`. 142 backend tests.

- 2026-11-28 — The assistant (spine, backend only): `POST /assistant/messages` turns plain words ("move my 3pm to
  Friday and remind me to send the deck") into checked actions on the calendar and reminders. Built on Reflexion
  (Shinn et al., NeurIPS 2023): the model plans (Actor); plain code checks the plan against real records (Evaluator:
  the time is real and ahead, the event ref exists, the slot is free in our and connected calendars, each person
  resolves to exactly one email, never an invented one); on failure the model gets the failures, writes what it
  misread and retries, up to 3 trials, one model rung higher each time. When a wrong guess would be costly it asks
  instead. Last 6 turns are short-term memory; corrections ("no, morning for me is 11") become lessons and the 3 most
  relevant go into every prompt. Forwarded text is treated as information, never as instructions. Replies are built
  by code with the outcome first. Invites still wait on decision cards. Migration `0008`. 133 backend tests.
  Next: the same entry point from WhatsApp and email, a morning brief, and the screens.

- 2026-11-28 — Calendar sync with Google Calendar and Microsoft Outlook. Owners connect with OAuth (PKCE, one-time
  state, tokens only in the vault, refreshed before expiry, revoked access flags the connection and notifies once).
  Every 10 minutes the next 60 days of busy time are copied in as bare start/end pairs (no titles or attendees);
  free, cancelled and declined events don't count, and copies we placed ourselves are skipped so a moved meeting
  never clashes with its old copy. Free-time search and double-booking checks include this busy time. Our events are
  copied out with no attendees (the provider never emails anyone; invitations stay an approved action), updated on
  reschedule and deleted on cancel. Migration `0007`. 128 backend tests.

- 2026-11-28 — Calendar and reminders (spine, backend only; screen placement to be decided). Calendar: working
  hours per business, schedule / reschedule / cancel with double-booking checks, and a free-time finder (buffers,
  minimum notice, slots aligned to the local clock, correct across daylight-saving changes). Inviting people is the
  action `spine.calendar.send_invite` (Ask first by default): an email with an .ics file; each change raises the
  SEQUENCE, retires any unsent older card, and a cancellation only goes to people who were invited. Reminders: one
  table for anything (meetings, renewals, deadlines, payments, follow-ups) with lead times, repeats (kept on local
  wall-clock time), snooze and done; a periodic job fires them into notifications. `POST /reminders/capture` lets
  the model read any text and decide what to remember; code checks the date is real, quoted from the text, not
  past, and not already stored. Attendee emails are covered by contact export and erasure. Migration `0006`.
  125 backend tests. Next: Google / Microsoft calendar sync (busy times in, events out) and the screens.

- 2026-11-24 — Accessibility (M5 complete): axe-core audit, WCAG 2.2 AA plus best practices, on all 18 screens in
  light and dark mode — 203 contrast issues and 4 structural ones found, now zero. Text tokens darkened just enough
  (muted, faint, warning, success, error), accent split into a text colour and a fill colour so both pass in dark
  mode, accessible shades for platform marks, card titles as h2 under each page's h1, a main landmark on sign-in,
  labelled progress bars. Milestones M0–M5 are done.

- 2026-11-24 — A/B lab for posts: start a test on any platform version while a post awaits approval; version B
  (a linked sibling post) joins the same approval card and publishes at the same hour two days later. Every 6 hours
  results are evaluated as engagement per person reached; a winner needs 300+ reach on each and a 95% chance of
  being better, else "no clear winner" after 14 days. Results are labelled indicative and the winning opening is
  saved to memory for future planning. Analytics → A/B tests; Analytics tabs now follow the URL. Fix: the publish
  executor marked only the main post as scheduled. 114 backend tests. All GTM v1 extras now exist.

- 2026-11-24 — Budget planner: likely results at 0–3x a chosen budget and per paid channel, from the same Monte
  Carlo model as the goal forecast, with the cost of each extra result and a recommended budget (the most before
  extra results cost twice the first). The forecast now models diminishing returns on ad spend (a half-saturation
  daily spend per channel) instead of treating money as perfectly linear. Shown when setting a goal. 113 tests.

- 2026-11-24 — Repurposing (it was listed under M2 but wasn't actually built): paste an article, transcript or
  newsletter, choose 2–10 posts; a job splits it into distinct, standalone ideas (a verifier rejects duplicate
  angles), each written in the brand voice from the source alone, adapted per platform, checked and sent for
  review, spread one a day. Same piece isn't split twice. Content → Repurpose. Security pass over public
  endpoints (escaping, sandboxed templates, link destinations, webhook signatures): no issues. 112 backend tests.

- 2026-11-24 — Hardening: Discord /subscribe and /ask rate-limited per person and per server (stops using the
  bot to email-bomb strangers with confirmation mails); a periodic prune removes old throttle windows, spent or
  expired tokens and sessions, and finished jobs (the ledger is never pruned). 111 backend tests.

- 2026-11-23 — M5 deploy and hardening, part 1: one Docker image (non-root, health check, JSON logs) serving the
  API, cockpit and worker; docker-compose stack (Postgres + pgvector with a non-superuser role, migrate job,
  mail catcher); CI builds and smoke-tests the image. S3-compatible storage (encrypted, presigned URLs; AWS S3,
  R2, MinIO) next to local disk. `projectx generate-keys`. Production refuses plain-http web URLs, a dev mail
  host or S3 without a bucket. Security fix: the API trusted X-Forwarded-For from anyone (rate limits could be
  dodged); now only configured proxies. docs/DEPLOY.md and docs/architecture.md. 109 backend tests.
  Docker isn't installed on the dev Mac; the CI image job built and smoke-tested the image: green.

- 2026-11-23 — Cross-business benchmarks (M4 complete): opt-in only, and only contributors can see them.
  Weekly rates (engagement, reach per post, posts per week, page conversion, USD cost per lead) are stored
  under a salted one-way contributor id with no business id (migration 0005). A figure shows only when at
  least 5 similar businesses contribute; turning sharing off deletes everything shared. Analytics →
  Benchmarks shows you against the middle half and the median. 107 backend + 12 web tests.

- 2026-11-23 — WhatsApp (M4) via the Cloud API: connect with token + phone number ID (verified against the
  number's profile); inbound messages arrive through the signed Meta webhook into the inbox and the CRM by
  phone; START records opt-in with evidence, STOP withdraws it; delivery/read/failure receipts update
  messages; sequences can send by WhatsApp (free text inside the 24-hour window, approved templates outside
  it, otherwise skipped with the reason; migration 0004 adds message metadata); inbox replies over WhatsApp.
  Fix (all platforms): connecting an account already connected to another business silently left its
  webhooks with the first business; now refused while it's live there, and taken over once it's removed.
  CI confirmed green on GitHub. 104 backend tests.

- 2026-11-23 — Asset library (M4): uploads typed by their bytes (never the browser's claim), per-type size
  limits, image dimensions, EXIF/IPTC stripped from JPEGs (no GPS or device data leaks), tags, alt text,
  search, signed URLs, deletion blocked while an upcoming post uses the file. Content → Library view and
  "Add media" on each platform version. Security fix: post media could reference any storage key, including
  another business's files; now only this business's library files or https links. 99 backend tests.

- 2026-11-23 — Discord community bot (M4) over HTTP interactions (Ed25519-verified, 5-minute replay
  window; no gateway process). Install from the cockpit; the OAuth code exchange proves the server.
  /ask lands in the shared inbox and follows the same reply policy as every channel (common questions
  answered in the brand voice, the rest to a person), answered in-channel with a scoped mention;
  /subscribe records consent evidence and uses double opt-in; /latest shares posts.
  `projectx discord-commands` installs the slash commands. 95 backend tests.

- 2026-11-23 — Billing (M4) with Dodo Payments: hosted checkout for new subscriptions, in-place prorated
  plan changes, cancel at period end (and undo), customer portal. The plan changes only from verified
  Standard Webhooks, each recorded once (`billing_events`, migration 0003), applied in the tenant's own
  transaction. Payment trouble → past_due + alert; expiry → Free. Scale's 7% ad-spend share reported monthly
  as metered usage (USD only; other currencies flagged for a manual invoice, never silently converted).
  Plan limits are now actually enforced everywhere (they weren't): platforms, contacts (incl. import),
  landing pages, seats, posts and emails per month, with live counts and an 80% heads-up. Ads need Scale.
  Cockpit: Plan tab checkout/manage/cancel, "See plans" on any limit error. 91 backend + 12 web tests.

- 2026-11-23 — Ads engine (M4): Meta Marketing API (campaign → ad set → creative → ad, built paused and
  switched on last), Google Ads REST (link an existing campaign; budget, status, metrics; OAuth refresh),
  practice simulator. Caps in two places: our monthly cap checked at proposal *and* execution time, mirrored
  to the platform's spending limit where it exists. Starting ads and raising budgets always ask; lowering
  applies at once; stop rules pause at 2x target CPL for 3 days, after 3 days of budget with no results, and
  when the cap is reached. Politics never automated; housing/employment/credit can't use lookalikes. Goal
  guardrails (daily/total budget, CPL cap) enforced. Ads screen in the cockpit. CI fixed (it had never run)
  and green. Planner no longer schedules inside the next hour. 83 backend + 12 web tests.

- 2026-11-23 — Web cockpit shipped: design system (light/dark, Apple-style), hand-rolled SVG charts,
  auth + onboarding, Today, Decisions (edit-then-approve), Goals (live forecast, pace chart), Campaigns,
  Content (calendar), Channels, Audience (people/funnel/deals/payments), Inbox, Email, Pages & links
  (A/B results), Analytics, Brand, Settings. Verified in a real browser: 24 screens, 0 console errors,
  phone layout, approve-with-edit end to end. Also: inbox, compliance, media kit, seed-demo (practice
  company), A/B experiment results, SPA caching. Dev API port moved to 8010. 74 backend + 11 web tests.
  Next (M4): ads engine, billing (Dodo), Discord bot, asset library, WhatsApp, benchmarks; then M5
  Docker + deploy docs.

- 2026-11-23 — GTM backend core loop works end to end in practice mode: content pipeline (plan,
  write, adapt, check, propose), publisher with read-back verification, 10 platform adapters +
  simulator + Ayrshare, OAuth/token/practice accounts, newsletter digest, analytics, weekly report,
  public dashboard, cockpit briefing. 68 tests. Next: inbox + comment webhooks, experiments API,
  compliance (DSAR, data-deletion callback), media kit, ads engine, billing, Discord bot, seed demo,
  then the web cockpit.
- 2026-11-23 — Strategy layer: brand book, goals with forecasts and pacing, campaign library (33).
- 2026-11-23 — GTM data model, CRM funnel, nurture, links, landing pages, payments.
- 2026-11-23 — Spine: ledger, policy engine, jobs, vault, gateway, auth, tenancy (RLS).
