/** Quotes: a price sent to a customer, who accepts or declines it on a page of their own. */

import { Plus, ScrollText } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, Facts, FormSheet, Loaded, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, Field, Input, PageHeader, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { recordPath } from "../registry";
import { TaxLine } from "./invoice-form";
import {
  BackLink,
  blankLine,
  CopyButton,
  CustomerPicker,
  cleanLines,
  type DraftLine,
  Go,
  hubPath,
  LinesEditor,
  LinesTable,
  ListLoaded,
  linesTotal,
  Notice,
  Pill,
  SumRow,
  WaitingNote,
} from "./parts";
import type { Contact, Quote, Receivables } from "./types";
import { quoteWord } from "./words";

const FULL_DATE = { day: "numeric", month: "short", year: "numeric" } as const;

/** Where a quote stands, as one whole sentence. */
function standing(q: Quote): string {
  if (q.status === "draft")
    return q.decision_id
      ? "It has not gone out yet: it waits for your yes."
      : "It has not gone out. You said no to sending it; you can ask again or take it back.";
  if (q.status === "sent") return "It is with the customer, who has not answered yet.";
  if (q.status === "accepted")
    return q.invoice_number
      ? `The customer accepted it, and invoice ${q.invoice_number} was drafted from it.`
      : "The customer accepted it.";
  if (q.status === "declined") return "The customer declined it.";
  if (q.status === "expired") return "Its date passed without an answer, so it can no longer be accepted.";
  if (q.status === "withdrawn") return "You took it back, so it can no longer be accepted.";
  return quoteWord(q).label;
}

/* ------------------------------------------------------------------ the tab */

export function QuotesTab({ bid, info }: { bid: string; info: Receivables }) {
  const navigate = useNavigate();
  const [adding, setAdding] = useState(false);
  const list = useList<Quote>(bpath(bid, "/finance/quotes?limit=50"));
  const columns: Column<Quote>[] = [
    {
      header: "Quote",
      cell: (q) => (
        <span>
          <span className="font-medium">{q.number}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">
            {q.customer_name ?? "No customer"}
          </span>
        </span>
      ),
    },
    { header: "Total", align: "right", cell: (q) => formatMoney(q.total_minor, q.currency) },
    { header: "Good until", cell: (q) => formatDate(q.valid_until) },
    { header: "Status", cell: (q) => <Pill word={quoteWord(q)} /> },
    {
      header: "Invoice",
      wide: true,
      cell: (q) =>
        q.invoice_id ? (
          <button
            type="button"
            className="font-medium text-link underline-offset-4 hover:underline"
            onClick={(e) => {
              e.stopPropagation();
              navigate({ to: hubPath(bid, q.invoice_id as string) as string });
            }}
          >
            {q.invoice_number ?? "Open the invoice"}
          </button>
        ) : (
          "—"
        ),
    },
  ];
  return (
    <>
      <Section
        title="Quotes"
        subtitle="Send a price to a customer. When they accept, the invoice is drafted for you."
        action={
          <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            New quote
          </Button>
        }
        flush
      >
        <ListLoaded list={list}>
          {(rows) => (
            <DataTable
              label="Quotes"
              rows={rows}
              columns={columns}
              rowKey={(q) => q.id}
              under={(q) => (q.status === "draft" && q.decision_id ? <CardHere bid={bid} id={q.decision_id} /> : null)}
              onRowClick={(q) => navigate({ to: hubPath(bid, q.id) as string })}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                <EmptyState
                  icon={<ScrollText className="size-5" aria-hidden />}
                  title="No quotes yet"
                  body="Send a price to a customer; when they accept, the invoice is drafted for you."
                  action={
                    <Button variant="primary" onClick={() => setAdding(true)}>
                      New quote
                    </Button>
                  }
                />
              }
            />
          )}
        </ListLoaded>
      </Section>
      <NewQuote bid={bid} info={info} open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

/* ------------------------------------------------------------------ write one */

function NewQuote({
  bid,
  info,
  open,
  onClose,
}: {
  bid: string;
  info: Receivables;
  open: boolean;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const [customer, setCustomer] = useState<Contact | null>(null);
  const [lines, setLines] = useState<DraftLine[]>([blankLine()]);
  const [days, setDays] = useState("30");
  const [notes, setNotes] = useState("");
  const ready = cleanLines(lines);
  const validDays = /^\d+$/.test(days) && Number(days) >= 1 && Number(days) <= 180;
  const save = useAction(
    () =>
      api.post<Quote>(bpath(bid, "/finance/quotes"), {
        lines: ready,
        contact_id: customer?.id,
        valid_days: Number(days),
        notes: notes.trim(),
      }),
    {
      invalidate: [bpath(bid, "/finance"), bpath(bid, "/decisions")],
      success: (q) =>
        q.decision_id ? "Saved. It goes to the customer once you say yes." : "Saved. It is on its way to the customer.",
      onSuccess: (q) => {
        setCustomer(null);
        setLines([blankLine()]);
        setDays("30");
        setNotes("");
        onClose();
        navigate({ to: hubPath(bid, q.id) as string });
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="New quote"
      subtitle="Saving it asks for your yes; only then does the customer get it."
      submit="Save quote"
      pending={save.isPending}
      disabled={!ready || !validDays}
      onSubmit={() => save.mutate()}
    >
      <CustomerPicker
        bid={bid}
        value={customer}
        onChange={setCustomer}
        hint="Without a customer who has an email, nothing is emailed: you copy the link and pass it on yourself."
      />
      <LinesEditor lines={lines} onChange={setLines} currency={info.currency} />
      <div className="rounded-xl bg-muted px-4 py-3">
        <SumRow label="Before tax" value={formatMoney(linesTotal(lines), info.currency)} strong />
        <TaxLine info={info} />
      </div>
      <Field
        label="Good for how many days"
        hint="After that the customer can no longer accept it."
        error={validDays ? null : "A number of days from 1 to 180."}
      >
        {(id) => (
          <Input
            id={id}
            inputMode="numeric"
            className="w-28 tabular"
            value={days}
            onChange={(e) => setDays(e.target.value.replace(/[^\d]/g, "").slice(0, 3))}
          />
        )}
      </Field>
      <Field label="Note for yourself" hint="Kept with the quote. The customer does not see it.">
        {(id) => (
          <Textarea
            id={id}
            maxLength={2000}
            className="min-h-16"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
        )}
      </Field>
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ one quote */

export function QuotePage({ bid, id }: { bid: string; id: string }) {
  const query = useApi<Quote>(bpath(bid, `/finance/quotes/${id}`), { refetchInterval: 15_000 });
  const invalidate = [bpath(bid, "/finance"), bpath(bid, "/decisions")];
  const again = useAction(() => api.post<Quote>(bpath(bid, `/finance/quotes/${id}/send`)), {
    invalidate,
    success: (q) => (q.decision_id ? "Waiting for your yes" : "On its way to the customer"),
  });
  const back = useAction(() => api.post<Quote>(bpath(bid, `/finance/quotes/${id}/withdraw`)), {
    invalidate,
    success: "Quote taken back",
  });
  return (
    <div>
      <BackLink bid={bid} tab="quotes" label="All quotes" />
      <Loaded query={query}>
        {(q) => {
          const customer = q.contact_id ? recordPath(bid, "contact", q.contact_id) : null;
          const takeBack = async () => {
            const yes = await ask({
              title: `Take back quote ${q.number}?`,
              body:
                q.status === "sent"
                  ? "The customer's link stops working and they can no longer accept it. They are not told: let them know yourself."
                  : "The quote is dropped and will not be sent.",
              confirmLabel: "Take it back",
              destructive: true,
            });
            if (yes) back.mutate();
          };
          return (
            <>
              <PageHeader
                title={
                  <span className="inline-flex flex-wrap items-center gap-3">
                    Quote {q.number}
                    <Pill word={quoteWord(q)} />
                  </span>
                }
                subtitle={q.customer_name ?? "No customer on this quote"}
                actions={
                  <>
                    {q.status === "draft" || q.status === "sent" ? (
                      <Button size="sm" variant="ghost" loading={back.isPending} onClick={takeBack}>
                        Take it back
                      </Button>
                    ) : null}
                    {q.status === "draft" && !q.decision_id ? (
                      <Button size="sm" variant="primary" loading={again.isPending} onClick={() => again.mutate()}>
                        Ask again to send it
                      </Button>
                    ) : null}
                    {q.invoice_id ? (
                      <Go
                        to={hubPath(bid, q.invoice_id)}
                        className="inline-flex h-8 items-center rounded-md bg-primary px-3 text-[13px] font-medium text-primary-foreground"
                      >
                        Open the invoice
                      </Go>
                    ) : null}
                  </>
                }
              />
              {q.status === "draft" && q.decision_id ? (
                <WaitingNote bid={bid} id={q.decision_id}>
                  This quote goes to the customer once you approve it.
                </WaitingNote>
              ) : (
                <Notice>{standing(q)}</Notice>
              )}

              <div className="grid gap-5 lg:grid-cols-3">
                <div className="min-w-0 lg:col-span-2">
                  <Section title="What it is for" flush>
                    <LinesTable lines={q.lines} currency={q.currency} />
                    <div className="border-t border-border px-5 py-3">
                      <SumRow label="Before tax" value={formatMoney(q.subtotal_minor, q.currency)} />
                      {q.tax_minor > 0 ? <SumRow label="Tax" value={formatMoney(q.tax_minor, q.currency)} /> : null}
                      <SumRow label="Total" value={formatMoney(q.total_minor, q.currency)} strong />
                    </div>
                  </Section>
                  {q.customer_url && q.status === "sent" ? (
                    <Section
                      title="The customer's page"
                      subtitle="Where they accept or decline. Pass the link on yourself if they did not get the email."
                    >
                      <div className="flex flex-wrap items-center gap-3">
                        <code className="min-w-0 flex-1 truncate rounded-md bg-muted px-3 py-2 text-[13px] text-foreground/80">
                          {q.customer_url}
                        </code>
                        <CopyButton text={q.customer_url} label="Copy the link" done="Link copied" />
                        <a
                          href={q.customer_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-sm font-medium text-link underline-offset-4 hover:underline"
                        >
                          See what they see
                        </a>
                      </div>
                    </Section>
                  ) : null}
                </div>
                <div className="min-w-0">
                  <Section title="Details">
                    <Facts
                      rows={[
                        [
                          "Customer",
                          q.contact_id && customer ? (
                            <Go key="customer" to={customer}>
                              {q.customer_name ?? "Open the customer"}
                            </Go>
                          ) : (
                            (q.customer_name ?? "No customer")
                          ),
                        ],
                        ["Good until", formatDate(q.valid_until, FULL_DATE)],
                        ["Written", formatDate(q.created_at, FULL_DATE)],
                        ["Answered", q.answered_at && q.status !== "withdrawn" ? formatDateTime(q.answered_at) : null],
                        [
                          "Taken back",
                          q.answered_at && q.status === "withdrawn" ? formatDateTime(q.answered_at) : null,
                        ],
                        ["The customer's reason", q.decline_reason],
                        ["Note for yourself", q.notes],
                      ]}
                    />
                  </Section>
                </div>
              </div>
            </>
          );
        }}
      </Loaded>
    </div>
  );
}
