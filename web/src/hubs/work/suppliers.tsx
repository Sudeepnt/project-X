/** Suppliers and the orders sent to them. An order goes out only after a yes. */

import { Truck } from "lucide-react";
import { useState } from "react";
import { DataTable, Facts, Loaded, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, PageHeader } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { listQuery, refresh, useSuppliers } from "./data";
import { OrderSheet, SupplierSheet } from "./forms";
import { billPath, decisionPath, workRecord } from "./links";
import type { Card, Order, Supplier } from "./types";
import { Back, categoryWord, day, Go, Note, OrderBadge, today, useGo, WaitingForYes } from "./words";

const isLate = (o: Order) => o.status === "sent" && o.due_on < today();

export function SuppliersTab({ bid }: { bid: string }) {
  const orders = useList<Order>(bpath(bid, "/ops/purchase-orders"));
  const suppliers = useSuppliers(bid);
  const [sheet, setSheet] = useState<"order" | "supplier" | null>(null);
  const go = useGo();
  return (
    <>
      <Section
        title="Orders"
        subtitle="What you ordered from suppliers. Nothing is sent until you say yes; mark an order delivered when it arrives."
        flush
        action={
          <Button variant="primary" onClick={() => setSheet("order")}>
            New order
          </Button>
        }
      >
        <Loaded query={listQuery(orders)}>
          {(rows) => (
            <DataTable
              label="Orders to suppliers"
              rows={rows}
              rowKey={(o) => o.id}
              under={(o) => (o.status === "draft" && o.decision_id ? <CardHere bid={bid} id={o.decision_id} /> : null)}
              onRowClick={(o) => go(workRecord(bid, o.id))}
              hasMore={orders.hasMore}
              onMore={orders.more}
              loadingMore={orders.loadingMore}
              empty={
                <EmptyState
                  icon={<Truck className="size-6" />}
                  title="No orders yet"
                  body="Order goods or work from a supplier here. Each order waits for your yes before it is emailed to them."
                  action={
                    <Button variant="primary" onClick={() => setSheet("order")}>
                      New order
                    </Button>
                  }
                />
              }
              columns={[
                {
                  header: "Order",
                  cell: (o) => (
                    <span className="block min-w-0 max-w-md">
                      <span className="block font-medium">
                        {o.vendor_name ?? "A supplier"}{" "}
                        <span className="font-normal text-muted-foreground">{o.number}</span>
                      </span>
                      <span className="block truncate text-[13px] text-muted-foreground">{o.description}</span>
                    </span>
                  ),
                },
                {
                  header: "Amount",
                  align: "right",
                  className: "whitespace-nowrap",
                  cell: (o) => formatMoney(o.amount_minor, o.currency),
                },
                {
                  header: "Needed by",
                  className: "whitespace-nowrap",
                  cell: (o) =>
                    isLate(o) ? <span className="text-destructive">Late: was {day(o.due_on)}</span> : day(o.due_on),
                },
                { header: "Status", cell: (o) => <OrderBadge value={o.status} /> },
                {
                  header: "For the job",
                  wide: true,
                  cell: (o) => o.project_name ?? <span className="text-muted-foreground">—</span>,
                },
              ]}
            />
          )}
        </Loaded>
      </Section>

      <Section
        title="Suppliers"
        subtitle="The people and firms you buy from."
        flush
        action={<Button onClick={() => setSheet("supplier")}>Add a supplier</Button>}
      >
        <Loaded query={listQuery(suppliers)} rows={2}>
          {(rows) => (
            <DataTable<Supplier>
              label="Suppliers"
              rows={rows}
              rowKey={(s) => s.id}
              hasMore={suppliers.hasMore}
              onMore={suppliers.more}
              loadingMore={suppliers.loadingMore}
              empty={
                <EmptyState
                  title="No suppliers yet"
                  body="Add the firms you buy from, with the email their orders should go to."
                  action={
                    <Button variant="primary" onClick={() => setSheet("supplier")}>
                      Add a supplier
                    </Button>
                  }
                />
              }
              columns={[
                { header: "Supplier", cell: (s) => <span className="font-medium">{s.name}</span> },
                { header: "Supplies", cell: (s) => s.service || <span className="text-muted-foreground">—</span> },
                {
                  header: "Orders go to",
                  cell: (s) =>
                    s.email || <span className="text-muted-foreground">No email: orders are only recorded</span>,
                },
                { header: "Bills in", wide: true, cell: (s) => s.currency },
              ]}
            />
          )}
        </Loaded>
      </Section>

      {sheet === "order" ? <OrderSheet bid={bid} onClose={() => setSheet(null)} /> : null}
      {sheet === "supplier" ? <SupplierSheet bid={bid} onClose={() => setSheet(null)} /> : null}
    </>
  );
}

/* ------------------------------------------------------------------ one order */

export function OrderPage({ bid, id }: { bid: string; id: string }) {
  const orders = useList<Order>(bpath(bid, "/ops/purchase-orders"));
  return (
    <div>
      <Back bid={bid} tab="suppliers">
        Suppliers
      </Back>
      <Loaded query={listQuery(orders)}>
        {(rows) => {
          const o = rows.find((x) => x.id === id);
          return o ? <OrderView bid={bid} o={o} /> : <EmptyState title="This order is no longer here" />;
        }}
      </Loaded>
    </div>
  );
}

function OrderView({ bid, o }: { bid: string; o: Order }) {
  // An order still waiting may have had its card answered: the card says which.
  const card = useApi<Card>(o.status === "draft" && o.decision_id ? bpath(bid, `/decisions/${o.decision_id}`) : null);
  const arrived = useAction(
    (invoice_ref: string) => api.post<Order>(bpath(bid, `/ops/purchase-orders/${o.id}/delivered`), { invoice_ref }),
    {
      invalidate: refresh(bid, "/ops/purchase-orders", "/ops/projects", "/decisions"),
      success: "Marked delivered. Their bill is booked; paying it waits for your yes.",
    },
  );
  const bill = o.bill_id ? billPath(bid, o.bill_id) : null;
  // An older order whose card was answered no still reads "draft": show what really happened.
  const status = o.status === "draft" && card.data && card.data.status !== "pending" ? "cancelled" : o.status;
  return (
    <>
      <PageHeader
        title={`${o.vendor_name ?? "Order"} ${o.number}`}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <OrderBadge value={status} />
            <span>{formatMoney(o.amount_minor, o.currency)}</span>
            <span>{isLate(o) ? `Late: was needed by ${day(o.due_on)}` : `Needed by ${day(o.due_on)}`}</span>
          </span>
        }
        actions={
          o.status === "sent" ? (
            <Button
              variant="primary"
              loading={arrived.isPending}
              onClick={async () => {
                const ref = await ask({
                  title: "Mark this order delivered?",
                  body: "The supplier's bill is booked, due in 14 days. Paying it then waits for your yes.",
                  confirmLabel: "Mark delivered",
                  input: { label: "The supplier's invoice number", placeholder: "INV-1042", required: true },
                });
                if (ref) arrived.mutate(ref);
              }}
            >
              Mark delivered
            </Button>
          ) : null
        }
      />
      <div className="mb-5 space-y-3">
        {o.status === "draft" && o.decision_id && card.data?.status === "pending" ? (
          <WaitingForYes bid={bid} decisionId={o.decision_id}>
            Nothing has been sent to the supplier.
          </WaitingForYes>
        ) : o.status === "draft" && card.data ? (
          <Note>You did not approve this order, so it was never sent. Make a new order if you still need it.</Note>
        ) : o.status === "cancelled" ? (
          <Note>You said no to this order, so it was never sent.</Note>
        ) : o.status === "sent" ? (
          <Note>
            {isLate(o)
              ? "Sent and now late. The supplier is asked once, by email, when it will arrive."
              : "Sent to the supplier. Mark it delivered when it arrives."}
          </Note>
        ) : o.status === "delivered" && o.pay_decision_id ? (
          <>
            <Note>
              Delivered, and the supplier's bill is booked.{" "}
              <Go to={decisionPath(bid, o.pay_decision_id)}>See the payment</Go> that was put to you for a yes.
            </Note>
            <CardHere bid={bid} id={o.pay_decision_id} />
          </>
        ) : null}
      </div>
      <Section title="The order">
        <p className="mb-4 whitespace-pre-wrap break-words text-sm leading-relaxed">{o.description}</p>
        <Facts
          rows={[
            ["Supplier", o.vendor_name],
            ["Amount", formatMoney(o.amount_minor, o.currency)],
            ["Needed by", day(o.due_on)],
            ["Kind of cost", categoryWord(o.category)],
            [
              "For the job",
              o.project_id && o.project_name ? (
                <Go key="j" to={workRecord(bid, o.project_id)}>
                  {o.project_name}
                </Go>
              ) : null,
            ],
            ["Made on", o.created_at ? formatDate(o.created_at) : null],
            [
              "Supplier's bill",
              o.bill_id ? (
                bill ? (
                  <Go key="b" to={bill}>
                    Booked
                  </Go>
                ) : (
                  "Booked"
                )
              ) : null,
            ],
          ]}
        />
      </Section>
    </>
  );
}
