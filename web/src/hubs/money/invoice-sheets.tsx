/** The sheets of one invoice: money that arrived, a credit, and what the invoice says about the customer. */
import { useState } from "react";
import { Facts, FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { Button, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import type { Billing, InvoiceWhole } from "./types";

/* ------------------------------------------------------------------ money that arrived for this invoice */

export function PaymentSheet({
  bid,
  inv,
  open,
  onClose,
  onDone,
}: {
  bid: string;
  inv: InvoiceWhole;
  open: boolean;
  onClose: () => void;
  onDone: () => void;
}) {
  const owed = inv.total_minor - inv.paid_minor;
  const [amount, setAmount] = useState<number | null>(owed);
  const [paidOn, setPaidOn] = useState("");
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const save = useAction(
    () =>
      api.post<{ counted_before: boolean }>(bpath(bid, `/finance/invoices/${inv.id}/payments`), {
        amount_minor: amount,
        paid_on: paidOn || undefined,
        reference: reference.trim() || undefined,
        description: note.trim() || undefined,
      }),
    {
      invalidate: [bpath(bid, "/finance"), bpath(bid, "/gtm/payments")],
      success: (r) =>
        r.counted_before ? "That payment was already recorded, so it was not counted again" : "Payment recorded",
      onSuccess: () => {
        onDone();
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={`Record a payment for ${inv.number}`}
      subtitle="For money that arrived outside a payment link: a bank transfer, cash, a cheque."
      submit="Record payment"
      pending={save.isPending}
      disabled={!amount || amount <= 0}
      onSubmit={() => save.mutate()}
    >
      <Field label="Amount received" hint={`${formatMoney(owed, inv.currency)} is still owed on this invoice.`}>
        {(id) => <MoneyInput id={id} value={amount} onChange={setAmount} currency={inv.currency} required />}
      </Field>
      <Field label="Day it arrived" hint="Leave empty for today.">
        {(id) => <Input id={id} type="date" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />}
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

/* ------------------------------------------------------------------ a credit: the customer pays less, or gets money back */

export function CreditSheet({
  bid,
  inv,
  open,
  onClose,
}: {
  bid: string;
  inv: InvoiceWhole;
  open: boolean;
  onClose: () => void;
}) {
  const [amount, setAmount] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const save = useAction(
    () =>
      api.post<{ decision_id: string | null }>(bpath(bid, `/finance/invoices/${inv.id}/credit-notes`), {
        amount_minor: amount,
        reason: reason.trim(),
      }),
    {
      invalidate: [bpath(bid, "/finance"), bpath(bid, "/decisions")],
      success: "Saved. The credit is given once you say yes.",
      onSuccess: () => {
        setAmount(null);
        setReason("");
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={`Give a credit on ${inv.number}`}
      subtitle="The customer owes that much less. If they have already paid it, the difference becomes a refund, which asks for its own yes."
      submit="Ask to give this credit"
      pending={save.isPending}
      disabled={!amount || amount <= 0 || reason.trim().length < 2}
      onSubmit={() => save.mutate()}
    >
      <Field
        label="Amount, tax included"
        hint={`At most ${formatMoney(inv.can_credit_minor, inv.currency)}: what has not been credited yet.`}
      >
        {(id) => <MoneyInput id={id} value={amount} onChange={setAmount} currency={inv.currency} required />}
      </Field>
      <Field label="Why" hint="Kept with the credit, for your records.">
        {(id) => (
          <Textarea
            id={id}
            required
            maxLength={500}
            className="min-h-16"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        )}
      </Field>
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ what the invoice says about the customer */

function countryName(code: string | null): string | null {
  if (!code) return null;
  try {
    return new Intl.DisplayNames(undefined, { type: "region" }).of(code.toUpperCase()) ?? code;
  } catch {
    return code;
  }
}

function BillingSheet({
  bid,
  billing,
  open,
  onClose,
}: {
  bid: string;
  billing: Billing;
  open: boolean;
  onClose: () => void;
}) {
  const [form, setForm] = useState({
    legal_name: billing.legal_name ?? "",
    address: billing.address ?? "",
    country: billing.country ?? "",
    tax_number: billing.tax_number ?? "",
    state: billing.state ?? "",
  });
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });
  const save = useAction(
    () =>
      api.put(bpath(bid, `/finance/customers/${billing.contact_id}/billing`), {
        legal_name: form.legal_name.trim() || null,
        address: form.address.trim(),
        country: form.country.trim() || null,
        tax_number: form.tax_number.trim() || null,
        state: form.state || null,
      }),
    { invalidate: [bpath(bid, "/finance")], success: "Saved", onSuccess: onClose },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="What invoices say about this customer"
      subtitle="Used on drafts and on new invoices. One already sent keeps what it said."
      submit="Save"
      pending={save.isPending}
      onSubmit={() => save.mutate()}
    >
      <Field label="Name to invoice" hint="The registered name, when it differs from the everyday one.">
        {(id) => (
          <Input
            id={id}
            maxLength={200}
            value={form.legal_name}
            onChange={(e) => set({ legal_name: e.target.value })}
          />
        )}
      </Field>
      <Field label="Address">
        {(id) => (
          <Textarea
            id={id}
            maxLength={1000}
            className="min-h-20"
            value={form.address}
            onChange={(e) => set({ address: e.target.value })}
          />
        )}
      </Field>
      <Field label="Country" hint="The two-letter code, like GB or US. Leave empty when it is your own country.">
        {(id) => (
          <Input
            id={id}
            maxLength={2}
            className="w-24 uppercase"
            value={form.country}
            onChange={(e) => set({ country: e.target.value.replace(/[^a-zA-Z]/g, "") })}
          />
        )}
      </Field>
      <Field label={billing.form.tax_number_label} hint={billing.form.tax_number_hint}>
        {(id) => (
          <Input id={id} maxLength={30} value={form.tax_number} onChange={(e) => set({ tax_number: e.target.value })} />
        )}
      </Field>
      {billing.form.states.length ? (
        <Field label="State" hint="Only needed when there is no tax number to read it from.">
          {(id) => (
            <Select id={id} value={form.state} onChange={(e) => set({ state: e.target.value })}>
              <option value="">Not set</option>
              {billing.form.states.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ) : null}
    </FormSheet>
  );
}

export function BillingBlock({ bid, contactId }: { bid: string; contactId: string }) {
  const [editing, setEditing] = useState(false);
  const query = useApi<Billing>(bpath(bid, `/finance/customers/${contactId}/billing`));
  return (
    <Section
      title="What invoices say about this customer"
      action={
        query.data ? (
          <Button size="sm" onClick={() => setEditing(true)}>
            Edit
          </Button>
        ) : null
      }
    >
      <Loaded query={query} rows={1}>
        {(b) => {
          const empty = !b.legal_name && !b.address && !b.country && !b.tax_number && !b.state;
          return (
            <>
              {empty ? (
                <p className="text-sm text-muted-foreground">
                  Nothing saved yet, so invoices carry only the customer's everyday name.
                </p>
              ) : (
                <Facts
                  rows={[
                    ["Name to invoice", b.legal_name],
                    ["Address", b.address],
                    ["Country", countryName(b.country)],
                    [b.form.tax_number_label, b.tax_number],
                    ["State", b.state_name],
                  ]}
                />
              )}
              {editing ? <BillingSheet bid={bid} billing={b} open onClose={() => setEditing(false)} /> : null}
            </>
          );
        }}
      </Loaded>
    </Section>
  );
}
