/** Bills: what the business owes, and the yes it takes to pay each one. */

import { ReceiptText } from "lucide-react";
import { useState } from "react";
import { DataTable, Facts, FormSheet, MoneyInput, Section, useParam, useTab } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Badge, Button, EmptyState, Field, Input, Segmented, Select, Sheet, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime, formatMoney, sentence } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { Help, Note, TextLink, useApprove, useBusiness, Waiting } from "./shared";
import type { Bill, BillKind } from "./types";
import { billStatus, cardPath, day, today } from "./words";

const SHOW = ["topay", "paid", "all"] as const;
const QUERY: Record<(typeof SHOW)[number], string> = {
  topay: "?status=open,approved",
  paid: "?status=paid&sort=-due",
  all: "?sort=-due",
};
const LABEL: Record<(typeof SHOW)[number], string> = { topay: "To pay", paid: "Paid", all: "All" };

const kindName = (kinds: BillKind[], key: string) => kinds.find((k) => k.key === key)?.label ?? sentence(key);
const late = (b: Bill) => (b.status === "open" || b.status === "approved") && b.due_date < today();

function AddBill({
  bid,
  kinds,
  open,
  onClose,
  onAdded,
}: {
  bid: string;
  kinds: BillKind[];
  open: boolean;
  onClose: () => void;
  onAdded: (b: Bill) => void;
}) {
  const { currency } = useBusiness(bid);
  const [supplier, setSupplier] = useState("");
  const [amount, setAmount] = useState<number | null>(null);
  const [due, setDue] = useState("");
  const [kind, setKind] = useState("");
  const [notes, setNotes] = useState("");
  const add = useAction(
    () =>
      api.post<Bill>(bpath(bid, "/finance/bills"), {
        supplier: supplier.trim(),
        amount_minor: amount,
        due_date: due,
        ...(kind ? { category: kind } : {}),
        notes: notes.trim(),
      }),
    {
      invalidate: [bpath(bid, "/finance"), bpath(bid, "/decisions")],
      success: "Bill added. Paying it waits for a yes.",
      onSuccess: (b) => {
        setSupplier("");
        setAmount(null);
        setDue("");
        setKind("");
        setNotes("");
        onClose();
        onAdded(b);
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a bill"
      subtitle="The cost is counted in your books today. Paying it is asked for separately, and nothing leaves your bank from here."
      submit="Add bill"
      pending={add.isPending}
      disabled={!supplier.trim() || !amount || !due}
      onSubmit={() => add.mutate()}
    >
      <Field label="Who it is from">
        {(id) => (
          <Input id={id} value={supplier} onChange={(e) => setSupplier(e.target.value)} maxLength={200} required />
        )}
      </Field>
      <Field label="Amount" hint="The full amount on the bill, tax included.">
        {(id) => <MoneyInput id={id} value={amount} onChange={setAmount} currency={currency} required />}
      </Field>
      <Field label="Due on">
        {(id) => <Input id={id} type="date" value={due} onChange={(e) => setDue(e.target.value)} required />}
      </Field>
      {kinds.length ? (
        <Field label="What it is for" hint="Decides which line of your reports the cost lands on.">
          {(id) => (
            <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">Choose, or leave as other</option>
              {kinds.map((k) => (
                <option key={k.key} value={k.key}>
                  {k.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ) : null}
      <Field label="Note" hint="Shown on the card that asks for the yes. Optional.">
        {(id) => <Textarea id={id} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000} />}
      </Field>
    </FormSheet>
  );
}

function BillSheet({
  bid,
  id,
  kinds,
  fromList,
  onClose,
}: {
  bid: string;
  id: string | undefined;
  kinds: BillKind[];
  fromList?: Bill;
  onClose: () => void;
}) {
  const one = useApi<Bill>(id ? bpath(bid, `/finance/bills/${id}`) : null);
  const bill = one.data ?? fromList;
  const card = useApi<{ status: string }>(bill?.decision_id ? bpath(bid, `/decisions/${bill.decision_id}`) : null);
  const approve = useApprove(bid, "Marked as paid. Your books follow in a moment.");
  const waiting = bill?.status === "open" && card.data?.status === "pending";
  return (
    <Sheet
      open={!!id}
      onOpenChange={(o) => !o && onClose()}
      title={bill?.supplier ?? "Bill"}
      subtitle={bill ? `${formatMoney(bill.amount_minor, bill.currency)}, due ${day(bill.due_date, true)}` : undefined}
    >
      {one.error && !bill ? (
        <Note tone="critical">This bill could not be found. It may have been removed.</Note>
      ) : !bill ? (
        <p className="text-sm text-muted-foreground">Reading the bill…</p>
      ) : (
        <div className="space-y-5">
          <Facts
            rows={[
              [
                "Where it stands",
                <Badge key="s" tone={billStatus(bill.status).tone}>
                  {billStatus(bill.status).label}
                </Badge>,
              ],
              ["Amount", formatMoney(bill.amount_minor, bill.currency)],
              [
                "Due on",
                <span key="d" className={cn(late(bill) && "text-destructive")}>
                  {late(bill) ? `${day(bill.due_date, true)}, overdue` : day(bill.due_date, true)}
                </span>,
              ],
              ["What it is for", kindName(kinds, bill.category)],
              ["Added", bill.created_at ? formatDateTime(bill.created_at) : null],
              ["Paid", bill.paid_at ? formatDateTime(bill.paid_at) : null],
              ["Note", bill.notes || null],
            ]}
          />
          {waiting && bill.decision_id ? (
            <>
              <Waiting
                bid={bid}
                id={bill.decision_id}
                yes={
                  <Button
                    size="sm"
                    variant="primary"
                    loading={approve.isPending}
                    onClick={() => approve.mutate({ id: bill.decision_id as string })}
                  >
                    I have paid this
                  </Button>
                }
              >
                This bill is not paid yet.
              </Waiting>
              <p className="text-[13px] text-muted-foreground">
                Pay it from your bank yourself. “I have paid this” only marks it paid in your books. If you upload the
                bank statement instead, the bill is marked paid by itself.
              </p>
            </>
          ) : bill.status === "open" && bill.decision_id && card.data ? (
            <Note>
              Nobody is being asked to pay this bill right now: its card was turned down or withdrawn.{" "}
              <TextLink to={cardPath(bid, bill.decision_id)}>Open the card</TextLink>
            </Note>
          ) : bill.status === "approved" ? (
            <Note>The yes was given. The bill is being marked paid.</Note>
          ) : null}
        </div>
      )}
    </Sheet>
  );
}

export function BillsTab({ bid }: { bid: string }) {
  const [show, setShow] = useTab(SHOW, "show");
  const bills = useList<Bill>(bpath(bid, `/finance/bills${QUERY[show]}`));
  const kinds = ((bills.first as { kinds?: BillKind[] } | undefined)?.kinds ?? []) as BillKind[];
  const [openId, setOpen] = useParam("bill");
  const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState<Bill | null>(null);
  return (
    <>
      {added?.decision_id ? (
        <div className="mb-5">
          <Waiting bid={bid} id={added.decision_id}>
            The bill from {added.supplier} is in your books. Paying it is waiting for a yes.
          </Waiting>
        </div>
      ) : null}
      <Section
        title="Bills"
        action={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Add a bill
          </Button>
        }
        flush
      >
        <Help flush>
          What you owe suppliers, staff and the tax office. Bills made by other parts of the product (pay day, refunds,
          tax) are listed too.
        </Help>
        <div className="px-5 pb-3">
          <Segmented
            size="sm"
            value={show}
            onChange={setShow}
            options={SHOW.map((s) => ({ value: s, label: LABEL[s] }))}
          />
        </div>
        {bills.error ? (
          <div className="px-5 pb-5">
            <Note tone="critical">
              The bills could not be read.{" "}
              <button type="button" className="font-medium underline" onClick={() => bills.refetch()}>
                Try again
              </button>
            </Note>
          </div>
        ) : bills.rows === undefined ? (
          <p className="px-5 pb-5 text-sm text-muted-foreground">Reading the bills…</p>
        ) : (
          <DataTable
            label="Bills"
            rows={bills.rows}
            rowKey={(b) => b.id}
            under={(b) => (b.status === "open" && b.decision_id ? <CardHere bid={bid} id={b.decision_id} /> : null)}
            onRowClick={(b) => setOpen(b.id)}
            hasMore={bills.hasMore}
            onMore={bills.more}
            loadingMore={bills.loadingMore}
            columns={[
              { header: "From", cell: (b) => b.supplier },
              { header: "For", cell: (b) => kindName(kinds, b.category), wide: true },
              { header: "Amount", align: "right", cell: (b) => formatMoney(b.amount_minor, b.currency) },
              {
                header: "Due",
                cell: (b) => (
                  <span className={cn(late(b) && "text-destructive")}>
                    {late(b) ? `${day(b.due_date, true)}, overdue` : day(b.due_date, true)}
                  </span>
                ),
              },
              {
                header: "Status",
                cell: (b) => <Badge tone={billStatus(b.status).tone}>{billStatus(b.status).label}</Badge>,
              },
            ]}
            empty={
              <EmptyState
                icon={<ReceiptText className="size-5" aria-hidden />}
                title={show === "topay" ? "Nothing to pay" : show === "paid" ? "No paid bills yet" : "No bills yet"}
                body="Add a bill when a supplier sends you one. It is counted in your costs, and paying it is asked for with a card."
                action={<Button onClick={() => setAdding(true)}>Add a bill</Button>}
              />
            }
          />
        )}
      </Section>
      <AddBill bid={bid} kinds={kinds} open={adding} onClose={() => setAdding(false)} onAdded={setAdded} />
      <BillSheet
        bid={bid}
        id={openId}
        kinds={kinds}
        fromList={bills.rows?.find((b) => b.id === openId)}
        onClose={() => setOpen(null)}
      />
    </>
  );
}
