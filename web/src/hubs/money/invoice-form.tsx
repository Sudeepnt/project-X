/** Write an invoice: a draft first, then the offer to send it (which asks for your yes). */

import { useState } from "react";
import { Facts, FormSheet } from "@/components/kit";
import { WhoseYes } from "@/components/review";
import { Button, Field, Sheet, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { bpath, useAction } from "@/lib/queries";
import {
  blankLine,
  CustomerPicker,
  cleanLines,
  type DraftLine,
  decisionPath,
  Go,
  hubPath,
  LinesEditor,
  linesTotal,
  SumRow,
} from "./parts";
import type { Contact, Invoice, Receivables } from "./types";
import { rateText } from "./words";

/** What the server adds on top of the lines, said in words: the screen does not work the tax out itself. */
export function TaxLine({ info }: { info: Receivables }) {
  if (info.tax_rate_bp <= 0)
    return <p className="text-[13px] text-muted-foreground">No tax is added: none is set up.</p>;
  return (
    <p className="text-[13px] text-muted-foreground">
      {info.tax_name} at {rateText(info.tax_rate_bp)} is added when you save.
    </p>
  );
}

export function NewInvoice({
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
  const [notes, setNotes] = useState("");
  const [saved, setSaved] = useState<Invoice | null>(null);
  const [card, setCard] = useState<string | null | undefined>(undefined);
  const ready = cleanLines(lines);
  const invalidate = [bpath(bid, "/finance"), bpath(bid, "/decisions")];

  const reset = () => {
    setCustomer(null);
    setLines([blankLine()]);
    setNotes("");
    setSaved(null);
    setCard(undefined);
  };
  const close = () => {
    onClose();
    reset();
  };
  const save = useAction(
    () =>
      api.post<Invoice>(bpath(bid, "/finance/invoices"), {
        lines: ready,
        contact_id: customer?.id,
        notes: notes.trim(),
      }),
    { invalidate, success: "Draft saved", onSuccess: setSaved },
  );
  const send = useAction(() => api.post<Invoice>(bpath(bid, `/finance/invoices/${saved?.id}/send`)), {
    invalidate,
    onSuccess: (r) => setCard(r.decision_id),
  });

  if (saved)
    return (
      <Sheet
        open={open}
        onOpenChange={(o) => !o && close()}
        title={`Draft ${saved.number} is saved`}
        subtitle="Nothing has been sent. Check it, then send it when you are ready."
      >
        <Facts
          rows={[
            ["Customer", saved.customer_name ?? "No customer"],
            ["Before tax", formatMoney(saved.subtotal_minor, saved.currency)],
            ["Tax", formatMoney(saved.tax_minor, saved.currency)],
            [
              "Total",
              <span key="total" className="font-semibold">
                {formatMoney(saved.total_minor, saved.currency)}
              </span>,
            ],
          ]}
        />
        {card === undefined ? (
          <div className="mt-6 flex flex-wrap justify-end gap-2">
            <Button variant="ghost" onClick={close}>
              Keep it as a draft
            </Button>
            <Button onClick={() => navigate({ to: hubPath(bid, saved.id) as string })}>Open it</Button>
            <Button variant="primary" loading={send.isPending} onClick={() => send.mutate()}>
              Send invoice
            </Button>
          </div>
        ) : (
          <div className="mt-6 space-y-4">
            {card ? (
              <p className="rounded-xl bg-warning/12 px-4 py-3 text-sm">
                <WhoseYes bid={bid} id={card} /> It goes to the customer once you approve it.{" "}
                <Go to={decisionPath(bid, card)}>Open the card</Go>
              </p>
            ) : (
              <p className="rounded-xl bg-muted px-4 py-3 text-sm">
                You let invoices go out by themselves, so this one is on its way.
              </p>
            )}
            <div className="flex justify-end gap-2">
              <Button onClick={() => navigate({ to: hubPath(bid, saved.id) as string })}>Open the invoice</Button>
              <Button variant="primary" onClick={close}>
                Done
              </Button>
            </div>
          </div>
        )}
      </Sheet>
    );

  return (
    <FormSheet
      open={open}
      onClose={close}
      title="New invoice"
      subtitle="It is saved as a draft first. Nothing is sent until you say so."
      submit="Save draft"
      pending={save.isPending}
      disabled={!ready}
      onSubmit={() => save.mutate()}
    >
      <CustomerPicker
        bid={bid}
        value={customer}
        onChange={setCustomer}
        hint="You can leave this empty, but then nothing is emailed: you send the PDF yourself."
      />
      <LinesEditor lines={lines} onChange={setLines} currency={info.currency} />
      <div className="rounded-xl bg-muted px-4 py-3">
        <SumRow label="Before tax" value={formatMoney(linesTotal(lines), info.currency)} strong />
        <TaxLine info={info} />
      </div>
      <Field label="Note on the invoice" hint="Printed at the bottom of the invoice. Leave empty for none.">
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
