/** One customer's whole story: money, jobs, contracts, questions and messages, each one step away. */
import { type ReactNode, useState } from "react";
import { Facts, Loaded, Section, Stat, Stats } from "@/components/kit";
import { OwnOn } from "@/components/own/on";
import { EmptyState, PageHeader } from "@/components/ui";
import { nameFor } from "@/lib/contact";
import { formatDate, formatDay, formatMoney, sentence } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { BackLink, Go, homeOf, hubPath, MoreButton, Status } from "./parts";
import { Group, Happened, LinkedIn, LinkedOut, LinkRow, LooksAfter } from "./shared";
import type { CustomerStory, ObjectView } from "./types";

const FIRST = 5;
function Rows<T>({ title, rows, row }: { title: string; rows: T[]; row: (r: T) => ReactNode }) {
  const [all, setAll] = useState(false);
  if (!rows.length) return null;
  return (
    <Section title={title} flush className="mb-0">
      <ul className="divide-y divide-border border-t border-border">{(all ? rows : rows.slice(0, FIRST)).map(row)}</ul>
      {!all && rows.length > FIRST ? <MoreButton onMore={() => setAll(true)} /> : null}
    </Section>
  );
}

/** Shown from the story itself, with amounts and dates; the rest comes from what is linked. */
const TOLD = new Set([
  "deal",
  "payment",
  "invoice",
  "subscription",
  "ticket",
  "project",
  "contract",
  "meeting",
  "decision",
]);

export function CustomerPage({ bid, id }: { bid: string; id: string }) {
  const story = useApi<CustomerStory>(bpath(bid, `/twin/customers/${encodeURIComponent(id)}`));
  const view = useApi<ObjectView>(bpath(bid, `/twin/objects/client/${encodeURIComponent(id)}`)).data;
  const home = homeOf(bid, "client", id);
  return (
    <div>
      <BackLink to={hubPath(bid)} label="Customers" />
      <Loaded query={story} rows={8}>
        {(s) => {
          const { contact: c, summary: n } = s;
          const money = (minor: number | null) => (minor === null ? null : formatMoney(minor, n.currency));
          const others = view?.links.in.filter((g) => !TOLD.has(g.kind)) ?? [];
          const nothing =
            !others.length &&
            ![s.deals, s.invoices, s.payments, s.projects, s.contracts, s.tickets, s.meetings].some((x) => x.length);
          return (
            <>
              <PageHeader
                title={nameFor({ ...c, company: null })}
                subtitle={[c.company, c.name ? c.email : null].filter(Boolean).join(", ")}
                actions={
                  <div className="flex flex-wrap items-center gap-3">
                    <Status value={c.stage} />
                    {home ? <Go to={home.to}>Open in {home.label}</Go> : null}
                  </div>
                }
              />
              <Stats>
                <Stat label="Paid you" value={money(n.received_minor)} />
                <Stat
                  label="Still owes you"
                  value={money(n.still_owed_minor)}
                  tone={n.overdue_invoices ? "critical" : undefined}
                  hint={
                    n.overdue_invoices === 1
                      ? "1 invoice is overdue"
                      : n.overdue_invoices
                        ? `${n.overdue_invoices} invoices are overdue`
                        : undefined
                  }
                />
                <Stat label="Jobs in progress" value={n.active_projects} />
                <Stat label="Open questions" value={n.open_tickets} tone={n.open_tickets ? "warning" : undefined} />
              </Stats>
              {n.next_date ? (
                <p className="mb-5 rounded-xl bg-muted px-4 py-3 text-sm">
                  Next date: <span className="font-medium">{formatDay(n.next_date.date)}</span>. {n.next_date.what}
                </p>
              ) : null}
              {nothing ? (
                <EmptyState
                  title="Nothing is linked to them yet"
                  body="A deal, an invoice, a job or a message shows here as soon as there is one."
                />
              ) : null}
              <div className="grid items-start gap-5 lg:grid-cols-2">
                <div className="flex min-w-0 flex-col gap-5">
                  <OwnOn bid={bid} kind="client" id={id} name={nameFor({ ...c, company: null })} />
                  <Rows
                    title="Deals"
                    rows={s.deals}
                    row={(d) => (
                      <LinkRow
                        key={d.id}
                        bid={bid}
                        kind="deal"
                        id={d.id}
                        name={d.title}
                        status={d.status}
                        right={money(d.value_minor)}
                      />
                    )}
                  />
                  <Rows
                    title="Invoices"
                    rows={s.invoices}
                    row={(i) => (
                      <LinkRow
                        key={i.id}
                        bid={bid}
                        kind="invoice"
                        id={i.id}
                        name={i.number}
                        status={i.status}
                        right={money(i.total_minor)}
                      />
                    )}
                  />
                  <Rows
                    title="Payments"
                    rows={s.payments}
                    row={(p) => (
                      <LinkRow
                        key={p.id}
                        bid={bid}
                        kind="payment"
                        id={p.id}
                        name={money(p.amount_minor) ?? "Payment"}
                        status={p.status}
                        right={p.paid_on ? formatDay(p.paid_on) : null}
                      />
                    )}
                  />
                  <Rows
                    title="Subscriptions"
                    rows={s.subscriptions}
                    row={(x) => (
                      <LinkRow
                        key={x.id}
                        bid={bid}
                        kind="subscription"
                        id={x.id}
                        name={x.renews ? `Renews ${formatDay(x.renews)}` : "Subscription"}
                        status={x.status}
                      />
                    )}
                  />
                  <Rows
                    title="Contracts"
                    rows={s.contracts}
                    row={(x) => (
                      <LinkRow
                        key={x.id}
                        bid={bid}
                        kind="contract"
                        id={x.id}
                        name={x.title}
                        status={x.status}
                        right={x.ends ? `Ends ${formatDay(x.ends)}` : null}
                      />
                    )}
                  />
                  <Rows
                    title="Promises in the contracts"
                    rows={s.obligations}
                    row={(o) => (
                      <LinkRow
                        key={o.id}
                        bid={bid}
                        kind="obligation"
                        id={o.id}
                        name={o.text}
                        right={formatDay(o.due)}
                      />
                    )}
                  />
                  {view ? <LooksAfter bid={bid} view={view} person /> : null}
                </div>
                <div className="flex min-w-0 flex-col gap-5">
                  <Rows
                    title="Jobs"
                    rows={s.projects}
                    row={(p) => (
                      <LinkRow
                        key={p.id}
                        bid={bid}
                        kind="project"
                        id={p.id}
                        name={p.name}
                        status={p.status}
                        right={p.due ? `Due ${formatDay(p.due)}` : null}
                      />
                    )}
                  />
                  <Rows
                    title="Questions they asked"
                    rows={s.tickets}
                    row={(t) => (
                      <LinkRow key={t.id} bid={bid} kind="ticket" id={t.id} name={t.subject} status={t.status} />
                    )}
                  />
                  <Rows
                    title="Meetings"
                    rows={s.meetings}
                    row={(m) => (
                      <LinkRow
                        key={m.id}
                        bid={bid}
                        kind="meeting"
                        id={m.id}
                        name={m.title}
                        right={m.starts ? formatDay(m.starts) : null}
                      />
                    )}
                  />
                  <LinkedIn bid={bid} of={{ kind: "client", id }} groups={others} />
                  {view ? <LinkedOut bid={bid} links={view.links.out} /> : null}
                  {s.recent_touches.length ? (
                    <Group title="Last times you were in touch">
                      {s.recent_touches.map((t, i) => (
                        // biome-ignore lint/suspicious/noArrayIndexKey: two touches of one day can read the same
                        <li key={i} className="flex justify-between gap-4 px-5 py-2.5 text-sm">
                          <span>
                            {sentence(t.kind)}
                            {t.channel ? <span className="text-muted-foreground"> ({sentence(t.channel)})</span> : null}
                          </span>
                          <span className="text-[13px] text-foreground/80">{t.on ? formatDay(t.on) : ""}</span>
                        </li>
                      ))}
                    </Group>
                  ) : null}
                  <div>
                    {view ? <Happened bid={bid} id={id} kind="client" trace={view.trace} person /> : null}
                    <Section title="About them">
                      <Facts
                        rows={[
                          ["Email", c.email],
                          ["Company", c.company],
                          ["Came from", c.source ? sentence(c.source) : null],
                          ["Known since", known(view)],
                        ]}
                      />
                    </Section>
                  </div>
                </div>
              </div>
            </>
          );
        }}
      </Loaded>
    </div>
  );
}
const known = (v?: ObjectView): string | null => {
  const at = v?.properties.find((p) => p.name === "created_at")?.value;
  return typeof at === "string" ? formatDate(at) : null;
};
