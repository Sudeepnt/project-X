# The business as objects, for programs

Everything a business does is already kept as things we know by name: a client, a deal, an invoice, a post, a contract.
Our own screens read them that way (`backend/src/projectx/spine/twin/`). Since 2026-12-31 a program outside this server
can too. We answer the open-source Ontology SDK for TypeScript (`@osdk/client` on npm, Apache-2.0): a program written
with it works against Project X without a change to the SDK. The code is `backend/src/projectx/spine/ontology/`.

## The four words

- **An object** is one thing the business has: this client, that invoice. Its **type** says what it is and which
  **properties** it has (an invoice has a number, a total, a due date, a status). There are 115 types.
- **A link** goes from one object to another: a client to their deals, a deal to its invoices, an invoice back to its
  client. Each can be followed both ways.
- **An action** is something that may be asked for: send this invoice, publish that post. Asking is not doing. By the
  same rules as on our screens, most of them become a card that waits for a person's yes, and the answer says so.
- **A function** works something out and changes nothing in the business: a margin, the days between two dates, the
  words in a PDF. They are the tools of the toolbox (`docs/TOOLBOX.md`).

## Using it

1. In Project X: Tools and extras, **Your own programs**, "Make a key". Pick what it may do (only read, or also ask) and
   how long it works. The key is shown once. The same page shows the address and the name of the business.
2. In the program:

   ```bash
   npm install @osdk/client @osdk/api
   ```

3. Make the typed names (`Client`, `Invoice`, `sendInvoice`) from the business's own map. `backend/tests/sdk/run.mjs`
   is a working example in 60 lines: it reads `…/fullMetadata` and hands it to `@osdk/generator`.
4. Ask:

   ```ts
   import { createClient } from "@osdk/client";
   import { Client, Invoice, sendInvoice } from "./business/index.js";

   const business = createClient(ADDRESS, ONTOLOGY, async () => KEY);

   const late = await business(Invoice)
     .where({ status: "sent", dueDate: { $lt: "2027-01-01" } })
     .fetchPage({ $orderBy: { dueDate: "asc" }, $pageSize: 50 });

   const invoices = await business(Client).where({ company: "Acme" }).pivotTo("deals").pivotTo("invoices").fetchPage();

   const byStatus = await business(Invoice).aggregate({
     $select: { $count: "unordered", "totalMinor:sum": "unordered" },
     $groupBy: { status: "exact" },
   });

   const { returnValue } = await business(sendInvoice).applyAction({ invoice: late.data[0] });
   // { status: "waiting", message: "It waits for a person to say yes. Nothing has been done yet.", decisionId: "…" }
   ```

`backend/tests/sdk/check.ts` does each of these and more, and runs with every change.

What to know about the values: money is in the currency's smallest unit (`totalMinor`), as text, because it can be larger
than a JavaScript number holds exactly. Values that hold several things (an invoice's lines) come as JSON text. An empty
value is left out. Times are UTC. A sum adds whatever is in the set, so group by `currency` where a business uses several.

## Who sees what

A program sees what the person behind it would see on our screens, and nothing in the answers hints at the rest: a type,
a property or an object they may not see reads the same as one that doesn't exist.

- **One business.** The database keeps businesses apart for this address as for every other.
- **Departments.** A person let into the books only sees the books: 14 types of the 115, and only the money cards.
- **Pay and staff records** are for the owner and admins. For anyone else those types and properties aren't in the map, so
  they can't be read, filtered on, sorted by, counted or reached through a link.
- **What our screens never show** (keys, hashes, file addresses) isn't in the map for anyone.
- **A key is less than its maker.** It acts for the person who made it, with their departments, only while they are in the
  business. It is never an admin, so it never sees pay or staff records, even when the owner made it. It opens this
  address for this business and nothing else in the product. It runs out (a week to a year), can be taken back at once,
  and is kept only as a hash. Making and taking back is on the record, and so is every action asked for with one.
- **Actions** go to the same function as the button on the screen: the same role, the same checks, the same rules, the same
  card. `$validateOnly` does the whole thing and takes it back, so it can't say yes to something the real asking would
  refuse. Answering a card is not an action: a program can never say yes.

`spine/twin/rows.py` is the one place that says which rows a person may see, for this address and for the Twin's own
pages. `Sight` in `spine/ontology/schema.py` is the one place that says which types and properties.

## The actions

`sendInvoice`, `creditInvoice`, `sendQuote`, `publishContent`, `publishEpisode`, `askForReview`, `writeToPerson`,
`raiseAdBudget`, `pauseAd`, `sendContractForSignature`, `orderFromVendor`, `changePrice`, `publishWebsite`; and for people,
not keys: `sendBoardReport` (the owner), `offerJob` and `removeAccess` (admins). Each answers with a `status`:

- `waiting`: there is a card and a person has to say yes (or do it by hand). Nothing has been done.
- `running`: this business's rules let it go without asking.
- `stopped`: the rules don't allow it, or the skill that does it is off or only being tried out.

The other registered actions are started by the work itself, not by asking, or are left to a person at the screen: a reply
to a customer (our screen sends it at once), closing the month, calendar invitations, village deals, filing tax, paying
bills and payroll, replies in the inbox, leave, trips and purchases.

## Supported, and not

| | Works | Refused, with a sentence |
|---|---|---|
| Reading | one object, pages, `$select`, sorting by any plain property, going through all of them | sorting by relevance |
| Filters | equal, one of, larger and smaller, empty, starts with, words in it, wildcards, and, or, not, an array holding a value | patterns (regex), nearly-the-same words, places on a map, relative dates |
| Sets | filter, union, intersect, subtract, following links, a list of given objects | sets of mixed types, interfaces, derived properties, nearest by meaning, saved sets |
| Adding up | count, sum, average, lowest, highest, how many different; by value, by steps, by ranges, by a second up to a year; always exact | percentiles |
| Actions | one at a time, checking first, what was made | many at once |
| Functions | the 57 that answer while you wait and that this server has the programs for | the slow ones the page puts in a queue |
| Other | | live updates, attachments and media, time series, branches, transactions |

Pages: each starts after the last object of the one before, so nothing repeats or goes missing when things are added
meanwhile. The data isn't held still: an object reads as it is when its page is read. At most 1,000 objects a page,
15 seconds a question, 600 requests a minute with one key.

## Adding to it

- **A new table that is a thing of the business:** add it to `TYPES` in `spine/twin/objects.py`. Its type, properties and
  links appear here by themselves. A test asks which department it belongs to (`schema.py`) if its name doesn't say, and
  whose rows they are if it has no `business_id` (`twin/rows.py`).
- **A new action:** one function in `asks.py`, calling what the screen's button calls.
- **A new function:** one in the toolbox.
- **A new version of the SDK:** raise it in `backend/tests/sdk/package.json`; the check says what broke. What we answer was
  learned from the SDK's published source, version 2.107.0. None of that source is in this repository; the SDK is only
  installed for the check.

## What comes next

1. A business adds its own object types and properties, without code, on a page made for it.
2. The things service companies work with that have no table yet: the client as a company with its people and their roles, a
   brief, a piece of work with its versions, a review round, an extra request, a monthly retainer, an estimate.
3. Live updates, so a program hears of a change instead of asking again.
4. Outside AI tools using the same map (MCP): types, actions and functions already carry the names, words and inputs it needs.
