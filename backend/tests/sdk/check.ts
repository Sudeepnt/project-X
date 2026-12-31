// What a program written with the Ontology SDK does with a business, one thing after another. Copied next to the client
// that `run.mjs` makes, so a wrong type in our map stops it before it runs.
import assert from "node:assert/strict";
import { ActionValidationError, createClient, isOk, type Osdk, PalantirApiError } from "@osdk/client";
import * as business from "./business/index.js";

const { PX_SDK_ADDRESS, PX_SDK_ONTOLOGY, PX_SDK_KEY, PX_SDK_KEY_ASK, PX_SDK_IDS } = process.env as Record<string, string>;
const ids = JSON.parse(PX_SDK_IDS) as { client: string; deal: string; invoice: string; draft: string; hidden: string };
const { Client, Deal, Decision, Invoice, Person, sendInvoice, creditInvoice, numberMargin } = business;
// What this one business added to its map without a developer: typed like the rest
const { Case, createCase, changeCase, caseCloseTheCase } = business;

const reader = createClient(PX_SDK_ADDRESS, PX_SDK_ONTOLOGY, async () => PX_SDK_KEY);
const asker = createClient(PX_SDK_ADDRESS, PX_SDK_ONTOLOGY, async () => PX_SDK_KEY_ASK);

const said: string[] = [];
async function step(name: string, work: () => Promise<void>): Promise<void> {
  try {
    await work();
    said.push(name);
  } catch (error) {
    console.error(`FAILED: ${name}`);
    throw error;
  }
}

/** Refused, by our own name for why, with a sentence a person can read. */
async function refused(work: Promise<unknown>, name: string): Promise<void> {
  await assert.rejects(work, (error) => {
    assert.ok(error instanceof PalantirApiError, String(error));
    assert.equal(error.errorName, name);
    assert.ok(error.errorDescription?.includes(" "));
    return true;
  });
}

await step("lists the object types, as this key sees them", async () => {
  const known = Object.keys(business);
  for (const name of ["Client", "Deal", "Invoice", "ContentItem", "sendInvoice", "numberMargin"]) {
    assert.ok(known.includes(name), name);
  }
  for (const name of ["Employee", "Candidate", "PayrollRun", "offerJob"]) assert.ok(!known.includes(name), name);
  const described = await reader.fetchMetadata(Invoice);
  assert.equal(described.primaryKeyApiName, "id");
  assert.equal(described.properties.totalMinor.type, "long");
  assert.equal(described.links.contact.targetType, "Client");
});

await step("fetches one object, typed", async () => {
  const client: Osdk.Instance<typeof Client> = await reader(Client).fetchOne(ids.client);
  assert.equal(client.$title, "Loop Client");
  assert.equal(client.$primaryKey, ids.client);
  const invoice = await reader(Invoice).fetchOne(ids.invoice);
  const total: string | undefined = invoice.totalMinor;
  assert.equal(total, "120000");
  assert.equal(invoice.issueDate?.length, 10);
});

await step("filters and sorts", async () => {
  const people = await reader(Person)
    .where({ $and: [{ source: { $eq: "import" } }, { leadScore: { $gte: 20 } }, { name: { $startsWith: "person" } }] })
    .fetchPage({ $orderBy: { leadScore: "desc" }, $select: ["name", "leadScore"] });
  assert.deepEqual(people.data.map((p) => p.leadScore), [60, 50, 40, 30, 20]);
  const none = await reader(Person).where({ $not: { source: { $isNull: false } } }).fetchPage();
  assert.ok(none.data.every((p) => p.source === undefined || p.source === ""));
  const two = await reader(Person).where({ name: { $in: ["Person 01", "Person 02"] } }).fetchPage();
  assert.equal(two.data.length, 2);
});

await step("pages through all of them", async () => {
  const all = reader(Person).where({ source: "import" });
  const first = await all.fetchPage({ $pageSize: 3 });
  assert.equal(first.data.length, 3);
  assert.equal(first.totalCount, "7");
  const second = await all.fetchPage({ $pageSize: 3, $nextPageToken: first.nextPageToken });
  const seen = new Set([...first.data, ...second.data].map((p) => p.id));
  assert.equal(seen.size, 6);
  let n = 0;
  for await (const person of all.asyncIter()) n += person.name ? 1 : 0;
  assert.equal(n, 7);
});

await step("follows a client to deals, to invoices, and back", async () => {
  const client = await reader(Client).fetchOne(ids.client);
  const deals = await client.$link.deals.fetchPage();
  assert.deepEqual(deals.data.map((d) => d.id), [ids.deal]);
  const invoices = await reader(Client).where({ id: ids.client }).pivotTo("deals").pivotTo("invoices").fetchPage();
  assert.deepEqual(invoices.data.map((i) => i.$primaryKey), [ids.invoice]);
  const back = await invoices.data[0].$link.contact.fetchOne();
  assert.equal(back.$primaryKey, ids.client);
  const both = reader(Deal).union(reader(Deal).where({ status: "won" }));
  assert.equal((await both.fetchPage()).data.length, 1);
});

await step("counts and adds up", async () => {
  const all = await reader(Person).where({ source: "import" }).aggregate({ $select: { $count: "unordered" } });
  assert.equal(all.$count, 7);
  const by = await reader(Person)
    .where({ source: "import" })
    .aggregate({ $select: { $count: "desc", "leadScore:max": "unordered" }, $groupBy: { company: "exact" } });
  assert.deepEqual(by.map((g) => [g.$group.company, g.$count, g.leadScore.max]), [["Acme", 4, 60], ["Zed", 3, 50]]);
});

await step("runs a function", async () => {
  const out = await reader(numberMargin).executeFunction({ cost: 60, price: 100 });
  assert.match(out.note, /40/);
  await refused(reader(numberMargin).executeFunction({ cost: -1 }), "QueryEncounteredUserFacingError");
});

await step("asks for an invoice to be sent, and is told it waits for a person", async () => {
  const draft = await asker(Invoice).fetchOne(ids.draft);
  const could = await asker(sendInvoice).applyAction({ invoice: draft }, { $validateOnly: true });
  assert.equal(could.result, "VALID");
  const { returnValue } = await asker(sendInvoice).applyAction({ invoice: draft });
  assert.equal(returnValue.status, "waiting");
  assert.match(returnValue.message, /Nothing has been done yet/);
  const card = await asker(Decision).fetchOne(returnValue.decisionId!);
  assert.equal(card.status, "pending");
  assert.equal(card.actionType, "finance.send_invoice");
  assert.equal((await asker(Invoice).fetchOne(ids.draft)).status, "draft");
});

await step("uses what the business added to its own map", async () => {
  const { returnValue: made } = await asker(createCase).applyAction({
    name: "Practice v. Example",
    client: ids.client,
    state: "open",
    caseNumber: "C-1",
    openedOn: "2026-12-01",
  });
  assert.equal(made.status, "done");
  await asker(createCase).applyAction({ name: "Another", client: ids.client, state: "waiting" });
  const found = await reader(Case).where({ state: "open", openedOn: { $lt: "2027-01-01" } }).fetchPage();
  assert.deepEqual(found.data.map((c) => c.$primaryKey), [made.objectId]);
  const one: Osdk.Instance<typeof Case> = found.data[0];
  const number: string | undefined = one.caseNumber;
  assert.equal(number, "C-1");
  const client = await one.$link.client.fetchOne();
  assert.equal(client.$primaryKey, ids.client);
  assert.equal((await client.$link.cases.fetchPage()).data.length, 2);
  const by = await reader(Case).aggregate({ $select: { $count: "unordered" }, $groupBy: { state: "exact" } });
  assert.deepEqual(by.map((g) => [g.$group.state, g.$count]).sort(), [["open", 1], ["waiting", 1]]);
  await asker(changeCase).applyAction({ case: one, court: "Example Court" });
  assert.equal((await reader(Case).fetchOne(one.id)).court, "Example Court");
  const { returnValue: asked } = await asker(caseCloseTheCase).applyAction({ case: one, howItEnded: "Settled" });
  assert.equal(asked.status, "waiting");
  assert.equal((await reader(Case).fetchOne(one.id)).state, "open");
});

await step("is told why something can't be done", async () => {
  await assert.rejects(
    asker(creditInvoice).applyAction({ invoice: ids.draft, amountMinor: "100", reason: "Late" }),
    (error) => error instanceof ActionValidationError && JSON.stringify(error.validation).includes("INVALID"),
  );
});

await step("is refused what it may not see or do", async () => {
  await refused(reader(sendInvoice).applyAction({ invoice: ids.draft }), "ApplyActionPermissionDenied");
  const missing = await reader(Invoice).fetchOneWithErrors(ids.hidden); // another business's invoice
  assert.ok(!isOk(missing));
  const staff = { ...Invoice, apiName: "Employee" } as unknown as typeof Invoice;
  await refused(reader(staff).fetchPage(), "ObjectTypeNotFound");
  const wrong = createClient(PX_SDK_ADDRESS, PX_SDK_ONTOLOGY, async () => "pxk_not-a-key");
  await refused(wrong(Invoice).fetchPage(), "Unauthorized");
});

console.log(JSON.stringify(said));
