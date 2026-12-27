/** The money that came in, however it came; and the way to type in a payment that arrived outside a link. */
import { Banknote, Plus } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, FormSheet, MoneyInput, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime, formatMoney } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { bpath, gpath, useAction, useList } from "@/lib/queries";
import { CustomerPicker, hubPath, ListLoaded, useLater } from "./parts";
import type { Contact, Payment, Receivables } from "./types";
import { cameBy } from "./words";

export function PaymentsTab({ bid, info }: { bid: string; info: Receivables }) {
  const navigate = useNavigate();
  const [adding, setAdding] = useState(false);
  const list = useList<Payment>(bpath(bid, "/finance/payments?limit=50"));
  const later = useLater(() => list.refetch());
  const columns: Column<Payment>[] = [
    {
      header: "Customer",
      cell: (p) => (
        <span>
          <span className="font-medium">{p.customer_name ?? "Unknown customer"}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">{formatDateTime(p.paid_at)}</span>
        </span>
      ),
    },
    {
      header: "Amount",
      align: "right",
      cell: (p) => (
        <span className={p.amount_minor < 0 ? "text-destructive" : undefined}>
          {formatMoney(p.amount_minor, p.currency)}
          {p.amount_minor < 0 ? (
            <Badge tone="critical" className="ms-2">
              Refund
            </Badge>
          ) : null}
        </span>
      ),
    },
    { header: "How it came", cell: (p) => cameBy(p.provider) },
    {
      header: "For invoice",
      cell: (p) =>
        p.invoice_id ? (
          <button
            type="button"
            className="font-medium text-link underline-offset-4 hover:underline"
            onClick={() => navigate({ to: hubPath(bid, p.invoice_id as string) as string })}
          >
            {p.invoice_number ?? "Open the invoice"}
          </button>
        ) : (
          <span className="text-muted-foreground">Not for an invoice</span>
        ),
    },
    { header: "Note", wide: true, cell: (p) => p.description ?? "—", className: "max-w-56 truncate" },
  ];
  return (
    <>
      <Section
        title="Payments"
        subtitle="Money paid through a payment link or matched from your bank shows here by itself."
        action={
          <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            Record a payment
          </Button>
        }
        flush
      >
        <ListLoaded list={list}>
          {(rows) => (
            <DataTable
              label="Payments"
              rows={rows}
              columns={columns}
              rowKey={(p) => p.id}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                <EmptyState
                  icon={<Banknote className="size-5" aria-hidden />}
                  title="No payments yet"
                  body="Money paid through a payment link shows here by itself. A bank transfer or cash you can type in."
                  action={
                    <Button variant="primary" onClick={() => setAdding(true)}>
                      Record a payment
                    </Button>
                  }
                />
              }
            />
          )}
        </ListLoaded>
      </Section>
      <RecordPayment bid={bid} info={info} open={adding} onClose={() => setAdding(false)} onDone={later} />
    </>
  );
}

function RecordPayment({
  bid,
  info,
  open,
  onClose,
  onDone,
}: {
  bid: string;
  info: Receivables;
  open: boolean;
  onClose: () => void;
  onDone: () => void;
}) {
  const [customer, setCustomer] = useState<Contact | null>(null);
  const [amount, setAmount] = useState<number | null>(null);
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const save = useAction(
    () =>
      api.post(gpath(bid, "/payments"), {
        contact_id: customer?.id,
        amount_minor: amount,
        reference: reference.trim() || undefined,
        description: note.trim() || undefined,
      }),
    {
      invalidate: [bpath(bid, "/finance"), gpath(bid, "/payments")],
      success: "Payment recorded",
      onSuccess: () => {
        setCustomer(null);
        setAmount(null);
        setReference("");
        setNote("");
        onDone();
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Record a payment"
      subtitle="For money that arrived outside a payment link: a bank transfer, cash, a cheque."
      submit="Record payment"
      pending={save.isPending}
      disabled={!customer || !amount || amount <= 0}
      onSubmit={() => save.mutate()}
    >
      <CustomerPicker
        bid={bid}
        value={customer}
        onChange={setCustomer}
        hint="It is set against this customer's oldest unpaid invoice. To pay one particular invoice, open that invoice and record the payment there."
      />
      <Field label="Amount received" hint="Money given back is not typed here: give a credit on the invoice instead.">
        {(id) => <MoneyInput id={id} value={amount} onChange={setAmount} currency={info.currency} required />}
      </Field>
      <Field label="Reference" hint="The bank's reference for it. The same reference is never counted twice.">
        {(id) => <Input id={id} maxLength={200} value={reference} onChange={(e) => setReference(e.target.value)} />}
      </Field>
      <Field label="Note">
        {(id) => <Input id={id} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}
