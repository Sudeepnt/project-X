/** Credits given on invoices, and the refunds that came out of them. A credit always starts from its invoice. */

import { Undo2 } from "lucide-react";
import { type Column, DataTable, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { EmptyState } from "@/components/ui";
import { formatDate, formatMoney } from "@/lib/format";
import { bpath, useList } from "@/lib/queries";
import { decisionPath, Go, hubPath, ListLoaded, Pill } from "./parts";
import type { CreditNote } from "./types";
import { creditWord } from "./words";

/** What a credit did, as one whole sentence. */
function outcome(c: CreditNote): string {
  const off = formatMoney(c.credited_minor, c.currency);
  const back = formatMoney(c.refund_minor, c.currency);
  if (c.status !== "issued")
    return c.decision_id ? "Nothing changes until you say yes." : "You said no, so nothing changed.";
  if (c.credited_minor > 0 && c.refund_minor > 0) return `${off} taken off the invoice, ${back} to refund.`;
  if (c.refund_minor > 0) return `${back} to refund.`;
  return `${off} taken off the invoice.`;
}

export function CreditsTab({ bid }: { bid: string }) {
  const list = useList<CreditNote>(bpath(bid, "/finance/credit-notes?limit=50"));
  const columns: Column<CreditNote>[] = [
    {
      header: "Credit",
      cell: (c) => (
        <span>
          <Go to={hubPath(bid, c.invoice_id)}>{c.number}</Go>
          <span className="block text-[13px] font-normal text-muted-foreground">
            {c.invoice_number
              ? `On ${c.invoice_number}${c.customer_name ? ` · ${c.customer_name}` : ""}`
              : (c.customer_name ?? "")}
          </span>
        </span>
      ),
    },
    { header: "Amount", align: "right", cell: (c) => formatMoney(c.amount_minor, c.currency) },
    { header: "Asked on", wide: true, cell: (c) => formatDate(c.created_at) },
    { header: "Status", cell: (c) => <Pill word={creditWord(c)} /> },
    {
      header: "What happened",
      cell: (c) => (
        <span className="text-foreground/80">
          {outcome(c)}{" "}
          {c.refund_decision_id && !c.decision_id ? (
            <Go to={decisionPath(bid, c.refund_decision_id)}>See the refund</Go>
          ) : null}
        </span>
      ),
    },
    { header: "Why", wide: true, cell: (c) => c.reason, className: "max-w-56 truncate" },
  ];
  return (
    <Section
      title="Credits and refunds"
      subtitle="A credit makes a customer owe less. What they had already paid above the new total goes back as a refund, which asks for its own yes."
      flush
    >
      <ListLoaded list={list}>
        {(rows) => (
          <DataTable
            label="Credits"
            rows={rows}
            columns={columns}
            rowKey={(c) => c.id}
            under={(c) =>
              c.decision_id || c.refund_decision_id ? (
                <CardHere bid={bid} id={c.decision_id ?? c.refund_decision_id} />
              ) : null
            }
            hasMore={list.hasMore}
            onMore={list.more}
            loadingMore={list.loadingMore}
            empty={
              <EmptyState
                icon={<Undo2 className="size-5" aria-hidden />}
                title="No credits yet"
                body="When a customer should pay less or get money back, open the invoice and choose Give a credit."
                action={
                  <Go to={hubPath(bid)} search={{ tab: "invoices" }}>
                    Go to your invoices
                  </Go>
                }
              />
            }
          />
        )}
      </ListLoaded>
    </Section>
  );
}
