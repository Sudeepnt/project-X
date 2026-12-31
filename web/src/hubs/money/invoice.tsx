/** One invoice, whole: what it says, what was paid, and everything that can be done with it. */

import { Download, Send } from "lucide-react";
import { useState } from "react";
import { Facts, Loaded, Section } from "@/components/kit";
import { OwnOn } from "@/components/own/on";
import { CardHere } from "@/components/review";
import { Badge, Button, PageHeader } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { recordPath } from "../registry";
import { BillingBlock, CreditSheet, PaymentSheet } from "./invoice-sheets";
import { settingsLink } from "./links";
import {
  BackLink,
  CopyButton,
  decisionPath,
  Go,
  hubPath,
  LinesTable,
  Notice,
  Pill,
  SumRow,
  useLater,
  WaitingNote,
} from "./parts";
import type { InvoiceWhole, Receivables } from "./types";
import { cameBy, cameFrom, creditWord, invoiceWord, rateText } from "./words";

const OPEN = ["sent", "partially_paid", "overdue"];

/** A plain link that looks like the small buttons beside it (the PDF opens in its own tab). */
function PdfLink({ href, label }: { href: string; label: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex h-8 items-center gap-1.5 rounded-md bg-accent px-3 text-[13px] font-medium text-foreground"
    >
      <Download className="size-4" aria-hidden />
      {label}
    </a>
  );
}

function reminded(n: number): string | null {
  if (n === 0) return null;
  if (n === 1) return "The customer was reminded once.";
  return `The customer was reminded ${n} times.`;
}

/* ------------------------------------------------------------------ the page */

export function InvoicePage({ bid, id, info }: { bid: string; id: string; info: Receivables | undefined }) {
  const [busy, setBusy] = useState(false);
  const query = useApi<InvoiceWhole>(bpath(bid, `/finance/invoices/${id}`), { refetchInterval: busy ? 2000 : 20_000 });
  const later = useLater(() => query.refetch());
  const settle = () => {
    setBusy(true);
    setTimeout(() => setBusy(false), 10_000);
    later();
  };
  const [paying, setPaying] = useState(false);
  const [crediting, setCrediting] = useState(false);
  const invalidate = [bpath(bid, "/finance"), bpath(bid, "/decisions")];
  const send = useAction(() => api.post<{ decision_id: string | null }>(bpath(bid, `/finance/invoices/${id}/send`)), {
    invalidate,
    success: (r) => (r.decision_id ? "Waiting for your yes" : "On its way to the customer"),
    onSuccess: settle,
  });
  const cancel = useAction(() => api.post(bpath(bid, `/finance/invoices/${id}/void`)), {
    invalidate,
    success: "Invoice cancelled",
  });

  return (
    <div>
      <BackLink bid={bid} tab="invoices" label="All invoices" />
      <Loaded query={query}>
        {(inv) => {
          const open = OPEN.includes(inv.status);
          const owed = inv.total_minor - inv.paid_minor;
          const received = inv.paid_minor - inv.credited_minor;
          const customer = inv.contact_id ? recordPath(bid, "contact", inv.contact_id) : null;
          const settings = settingsLink(bid);
          const askCancel = async () => {
            const yes = await ask({
              title: `Cancel invoice ${inv.number}?`,
              body:
                inv.status === "draft"
                  ? "The draft is dropped. This can't be undone."
                  : "It is taken out of your books and can't be brought back. The customer is not told: let them know yourself.",
              confirmLabel: "Yes, cancel it",
              destructive: true,
            });
            if (yes) cancel.mutate();
          };
          return (
            <>
              <PageHeader
                title={
                  <span className="inline-flex flex-wrap items-center gap-3">
                    Invoice {inv.number}
                    <Pill word={invoiceWord(inv)} />
                    {inv.escalated ? (
                      <Badge tone="critical" className="tracking-normal">
                        Needs you
                      </Badge>
                    ) : null}
                  </span>
                }
                subtitle={inv.customer_name ?? "No customer on this invoice"}
                actions={
                  <>
                    <PdfLink
                      href={bpath(bid, `/finance/invoices/${inv.id}/pdf`)}
                      label={inv.status === "draft" ? "Preview PDF" : "Open PDF"}
                    />
                    {open ? (
                      <Button size="sm" onClick={() => setPaying(true)}>
                        Record a payment
                      </Button>
                    ) : null}
                    {inv.can_credit_minor > 0 ? (
                      <Button size="sm" onClick={() => setCrediting(true)}>
                        Give a credit
                      </Button>
                    ) : null}
                    {inv.status !== "void" && inv.paid_minor === 0 ? (
                      <Button size="sm" variant="ghost" loading={cancel.isPending} onClick={askCancel}>
                        Cancel invoice
                      </Button>
                    ) : null}
                    {inv.status === "draft" && !inv.decision_id ? (
                      <Button
                        size="sm"
                        variant="primary"
                        icon={<Send className="size-4" aria-hidden />}
                        loading={send.isPending}
                        onClick={() => send.mutate()}
                      >
                        Send invoice
                      </Button>
                    ) : null}
                  </>
                }
              />

              {inv.status === "draft" && inv.decision_id ? (
                <WaitingNote bid={bid} id={inv.decision_id}>
                  This invoice goes to the customer once you approve it.
                </WaitingNote>
              ) : null}
              {inv.status === "draft" && !inv.contact_id ? (
                <Notice>There is no customer on this invoice, so nothing is emailed. Send the PDF yourself.</Notice>
              ) : null}
              {inv.escalated ? (
                <Notice tone="warning">
                  This invoice is so late that reminders have stopped. What happens next is your call.
                </Notice>
              ) : null}
              {open && info && !info.says_how_to_pay && !info.takes_online_payments ? (
                <Notice tone="warning">
                  This invoice doesn't say how to pay.{" "}
                  <Go to={settings.to} search={settings.search}>
                    Add your bank details
                  </Go>{" "}
                  for the next ones.
                </Notice>
              ) : null}

              <div className="grid gap-5 lg:grid-cols-3">
                <div className="min-w-0 lg:col-span-2">
                  <Section title="What it is for" flush>
                    <LinesTable lines={inv.lines} currency={inv.currency} />
                    <div className="border-t border-border px-5 py-3">
                      <SumRow label="Before tax" value={formatMoney(inv.subtotal_minor, inv.currency)} />
                      {inv.tax_lines.length ? (
                        inv.tax_lines.map((t) => (
                          <SumRow
                            key={t.name}
                            label={`${t.name} at ${rateText(t.rate_bp)}`}
                            value={formatMoney(t.minor, inv.currency)}
                          />
                        ))
                      ) : inv.tax_minor > 0 ? (
                        <SumRow
                          label={`Tax at ${rateText(inv.tax_rate_bp)}`}
                          value={formatMoney(inv.tax_minor, inv.currency)}
                        />
                      ) : null}
                      <SumRow label="Total" value={formatMoney(inv.total_minor, inv.currency)} strong />
                      {received !== 0 ? (
                        <SumRow label="Money received" value={formatMoney(received, inv.currency)} />
                      ) : null}
                      {inv.credited_minor > 0 ? (
                        <SumRow label="Taken off by credits" value={formatMoney(inv.credited_minor, inv.currency)} />
                      ) : null}
                      {inv.status !== "draft" && inv.status !== "void" ? (
                        <SumRow label="Still owed" value={formatMoney(owed, inv.currency)} strong />
                      ) : null}
                    </div>
                  </Section>

                  {open ? (
                    <Section
                      title="Payment link"
                      subtitle="The customer opens it to pay what is still owed. It never charges a paid invoice twice."
                    >
                      {info?.takes_online_payments ? (
                        <PayLink bid={bid} id={inv.id} />
                      ) : (
                        <p className="text-sm text-foreground/80">
                          Paying online isn't set up yet. <Go to={`/b/${bid}/tools`}>Connect a payment provider</Go> and
                          every invoice gets a link the customer can pay from.
                        </p>
                      )}
                    </Section>
                  ) : null}

                  {inv.payments.length ? (
                    <Section title="Money received for this invoice" flush>
                      <ul className="divide-y divide-border border-t border-border">
                        {inv.payments.map((p) => (
                          <li key={p.id} className="flex items-start justify-between gap-4 px-5 py-3 text-sm">
                            <div className="min-w-0">
                              <p>{formatDateTime(p.paid_at)}</p>
                              <p className="mt-0.5 text-[13px] text-muted-foreground">
                                {cameBy(p.provider)}
                                {p.description ? ` · ${p.description}` : ""}
                              </p>
                            </div>
                            <p
                              className={`shrink-0 font-medium tabular ${p.amount_minor < 0 ? "text-destructive" : ""}`}
                            >
                              {formatMoney(p.amount_minor, p.currency)}
                            </p>
                          </li>
                        ))}
                      </ul>
                    </Section>
                  ) : null}

                  {inv.credit_notes.length ? (
                    <Section title="Credits on this invoice" flush>
                      <ul className="divide-y divide-border border-t border-border">
                        {inv.credit_notes.map((c) => (
                          <li key={c.id} className="px-5 py-3 text-sm">
                            <div className="flex items-start justify-between gap-4">
                              <p className="inline-flex flex-wrap items-center gap-2 font-medium">
                                {c.number} <Pill word={creditWord(c)} />
                              </p>
                              <p className="shrink-0 font-medium tabular">{formatMoney(c.amount_minor, c.currency)}</p>
                            </div>
                            <p className="mt-0.5 text-[13px] text-muted-foreground">{c.reason}</p>
                            {c.decision_id ? <CardHere bid={bid} id={c.decision_id} read className="mt-2" /> : null}
                            {c.refund_minor > 0 ? (
                              <div className="mt-1 text-[13px] text-foreground/80">
                                {formatMoney(c.refund_minor, c.currency)} of it goes back to the customer as a refund.{" "}
                                {c.refund_decision_id ? (
                                  <CardHere
                                    bid={bid}
                                    id={c.refund_decision_id}
                                    className="mt-2"
                                    otherwise={<Go to={decisionPath(bid, c.refund_decision_id)}>See the refund</Go>}
                                  />
                                ) : null}
                              </div>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    </Section>
                  ) : null}
                </div>

                <div className="min-w-0">
                  <Section title="Details">
                    <Facts
                      rows={[
                        [
                          "Customer",
                          inv.contact_id && customer ? (
                            <Go key="customer" to={customer}>
                              {inv.customer_name ?? "Open the customer"}
                            </Go>
                          ) : (
                            (inv.customer_name ?? "No customer")
                          ),
                        ],
                        [
                          "Sent on",
                          inv.issue_date
                            ? formatDate(inv.issue_date, { day: "numeric", month: "short", year: "numeric" })
                            : null,
                        ],
                        [
                          "Due",
                          inv.due_date
                            ? formatDate(inv.due_date, { day: "numeric", month: "short", year: "numeric" })
                            : null,
                        ],
                        [
                          "Paid on",
                          inv.paid_at
                            ? formatDate(inv.paid_at, { day: "numeric", month: "short", year: "numeric" })
                            : null,
                        ],
                        ["Made", formatDate(inv.created_at, { day: "numeric", month: "short", year: "numeric" })],
                        ["How it came about", cameFrom(inv.source)],
                        [
                          "From the quote",
                          inv.quote ? (
                            <Go key="quote" to={hubPath(bid, inv.quote.id)}>
                              {inv.quote.number}
                            </Go>
                          ) : null,
                        ],
                        ["Note on the invoice", inv.notes],
                      ]}
                    />
                    {reminded(inv.reminders_sent.length) ? (
                      <p className="mt-3 text-[13px] text-muted-foreground">{reminded(inv.reminders_sent.length)}</p>
                    ) : null}
                  </Section>

                  {inv.parties.buyer || inv.parties.seller ? (
                    <Section title="As it was sent" subtitle="Later changes to your details or theirs don't alter it.">
                      <Facts
                        rows={[
                          ["From", inv.parties.seller?.name],
                          ["Your address", inv.parties.seller?.address],
                          ["Your tax number", inv.parties.seller?.tax_number],
                          ["To", inv.parties.buyer?.name],
                          ["Their address", inv.parties.buyer?.address],
                          ["Their tax number", inv.parties.buyer?.tax_number],
                          ["Place of supply", inv.place_of_supply],
                        ]}
                      />
                    </Section>
                  ) : null}

                  <div className="mb-4 flex flex-col gap-4 empty:hidden">
                    <OwnOn bid={bid} kind="invoice" id={inv.id} name={inv.number} />
                  </div>
                  {inv.contact_id ? <BillingBlock bid={bid} contactId={inv.contact_id} /> : null}
                </div>
              </div>

              {paying ? (
                <PaymentSheet bid={bid} inv={inv} open onClose={() => setPaying(false)} onDone={settle} />
              ) : null}
              {crediting ? <CreditSheet bid={bid} inv={inv} open onClose={() => setCrediting(false)} /> : null}
            </>
          );
        }}
      </Loaded>
    </div>
  );
}

function PayLink({ bid, id }: { bid: string; id: string }) {
  const link = useApi<{ url: string }>(bpath(bid, `/finance/invoices/${id}/pay-link`));
  return (
    <Loaded query={link} rows={1}>
      {(l) => (
        <div className="flex flex-wrap items-center gap-3">
          <code className="min-w-0 flex-1 truncate rounded-md bg-muted px-3 py-2 text-[13px] text-foreground/80">
            {l.url}
          </code>
          <CopyButton text={l.url} label="Copy payment link" done="Payment link copied" />
        </div>
      )}
    </Loaded>
  );
}
