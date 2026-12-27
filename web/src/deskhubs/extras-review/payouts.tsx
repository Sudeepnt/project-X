/** What we owe the partners whose skills businesses pay for. The money is sent by hand, then marked here. */
import { useState } from "react";
import { DataTable, FormSheet, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import type { Owed } from "./types";
import { MARKET, monthWord } from "./words";

const PATH = `${MARKET}/payouts`;

export function Payouts() {
  const owed = useApi<{ items: Owed[] }>(PATH);
  const [paying, setPaying] = useState<Owed | null>(null);
  const [reference, setReference] = useState("");
  const pay = useAction(
    () =>
      api.post(`${PATH}/${paying?.partner_id}/paid`, {
        through: paying?.through,
        amount_minor: paying?.owed_minor,
        reference: reference.trim(),
      }),
    {
      invalidate: [PATH],
      success: "Marked as paid. We wrote to them.",
      onSuccess: () => setPaying(null),
    },
  );
  const months = (o: Owed) =>
    o.from === o.through ? monthWord(o.from) : `${monthWord(o.from)} to ${monthWord(o.through)}`;
  return (
    <Section
      title="What we owe partners"
      subtitle="Their share of what businesses paid. Send the money first, then mark it here."
      flush
    >
      <Loaded query={owed}>
        {({ items }) => (
          <DataTable
            label="What we owe partners"
            rows={items}
            rowKey={(o) => o.partner_id}
            empty={<EmptyState title="Nothing owed" body="Every partner has been paid what they earned so far." />}
            columns={[
              {
                header: "Partner",
                cell: (o) => (
                  <span className="block">
                    <span className="block font-medium">{o.name}</span>
                    <span className="block break-all text-[13px] font-normal text-muted-foreground">{o.email}</span>
                  </span>
                ),
              },
              { header: "For", cell: months },
              { header: "Owed", align: "right", cell: (o) => formatMoney(o.owed_minor, o.currency) },
              {
                header: "",
                align: "right",
                cell: (o) => (
                  <Button
                    size="sm"
                    aria-label={`Mark ${o.name} as paid`}
                    onClick={() => {
                      setReference("");
                      setPaying(o);
                    }}
                  >
                    Mark as paid
                  </Button>
                ),
              },
            ]}
          />
        )}
      </Loaded>
      <FormSheet
        open={!!paying}
        onClose={() => setPaying(null)}
        title={paying ? `${formatMoney(paying.owed_minor, paying.currency)} to ${paying.name}` : ""}
        subtitle={paying ? `Their share for ${months(paying)}. Marking it does not send any money.` : undefined}
        submit="It is paid"
        pending={pay.isPending}
        onSubmit={() => pay.mutate()}
      >
        <Field label="Payment reference" hint="From your bank. They see it in the email we send them.">
          {(id) => <Input id={id} maxLength={200} value={reference} onChange={(e) => setReference(e.target.value)} />}
        </Field>
      </FormSheet>
    </Section>
  );
}
