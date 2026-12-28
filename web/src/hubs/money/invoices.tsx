/** The Invoices tab: every invoice, filtered and searched by the server, and the way to write one. */

import { FileText, Plus, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { type Column, DataTable, Section, useParam } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Badge, Button, EmptyState, Input, Segmented } from "@/components/ui";
import { formatDate, formatMoney } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { bpath, useList } from "@/lib/queries";
import { NewInvoice } from "./invoice-form";
import { hubPath, ListLoaded, Pill } from "./parts";
import type { Invoice, Receivables } from "./types";
import { invoiceWord } from "./words";

const FILTERS = [
  { value: "all", label: "All", status: "" },
  { value: "draft", label: "Drafts", status: "draft" },
  { value: "open", label: "Sent", status: "sent,partially_paid" },
  { value: "overdue", label: "Overdue", status: "overdue" },
  { value: "paid", label: "Paid", status: "paid" },
  { value: "void", label: "Cancelled", status: "void" },
] as const;
type Filter = (typeof FILTERS)[number]["value"];

const OPEN = ["sent", "partially_paid", "overdue"];
export const stillOwed = (i: Invoice) => (OPEN.includes(i.status) ? i.total_minor - i.paid_minor : null);

export function InvoicesTab({ bid, info }: { bid: string; info: Receivables }) {
  const navigate = useNavigate();
  const [shown, setShown] = useParam("show");
  const filter = FILTERS.find((f) => f.value === shown) ?? FILTERS[0];
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 300);
    return () => clearTimeout(t);
  }, [text]);

  const query = new URLSearchParams({ limit: "50" });
  if (filter.status) query.set("status", filter.status);
  if (q) query.set("q", q);
  const list = useList<Invoice>(bpath(bid, `/finance/invoices?${query}`));
  const open = (i: Invoice) => navigate({ to: hubPath(bid, i.id) as string });

  const columns: Column<Invoice>[] = [
    {
      header: "Invoice",
      cell: (i) => (
        <span>
          <span className="font-medium">{i.number}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">
            {i.customer_name ?? "No customer"}
          </span>
        </span>
      ),
    },
    { header: "Total", align: "right", cell: (i) => formatMoney(i.total_minor, i.currency) },
    { header: "Still owed", align: "right", cell: (i) => formatMoney(stillOwed(i), i.currency) },
    { header: "Due", cell: (i) => formatDate(i.due_date), wide: true },
    {
      header: "Status",
      cell: (i) => (
        <span className="inline-flex flex-wrap items-center gap-1.5">
          <Pill word={invoiceWord(i)} />
          {i.escalated ? <Badge tone="critical">Needs you</Badge> : null}
        </span>
      ),
    },
  ];
  const untouched = filter.value === "all" && !q;

  return (
    <>
      <Section
        title="Invoices"
        subtitle="Drafts appear here by themselves when a deal is won, a quote is accepted or a project step is finished."
        action={
          <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            New invoice
          </Button>
        }
        flush
      >
        <div className="flex flex-wrap items-center gap-3 px-5 pb-4">
          <div className="-mx-1 max-w-full overflow-x-auto px-1 [scrollbar-width:none]">
            <Segmented<Filter>
              size="sm"
              value={filter.value}
              onChange={(v) => setShown(v === "all" ? null : v)}
              options={FILTERS.map((f) => ({ value: f.value, label: f.label }))}
            />
          </div>
          <div className="relative min-w-40 flex-1 sm:max-w-xs">
            <Search
              className="pointer-events-none absolute top-1/2 start-3 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden
            />
            <Input
              aria-label="Search invoices"
              className="h-9 ps-9 text-sm"
              placeholder="Search by number or customer"
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          </div>
        </div>
        <ListLoaded list={list}>
          {(rows) => (
            <DataTable
              label="Invoices"
              rows={rows}
              columns={columns}
              rowKey={(i) => i.id}
              under={(i) => (i.status === "draft" && i.decision_id ? <CardHere bid={bid} id={i.decision_id} /> : null)}
              onRowClick={open}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                untouched ? (
                  <EmptyState
                    icon={<FileText className="size-5" aria-hidden />}
                    title="No invoices yet"
                    body="When a deal is won or a quote is accepted, the invoice is drafted here for you to check. You can also write one yourself."
                    action={
                      <Button variant="primary" onClick={() => setAdding(true)}>
                        New invoice
                      </Button>
                    }
                  />
                ) : (
                  <EmptyState title="No invoices match" body="Try another filter, or clear the search." />
                )
              }
            />
          )}
        </ListLoaded>
      </Section>
      <NewInvoice bid={bid} info={info} open={adding} onClose={() => setAdding(false)} />
    </>
  );
}
