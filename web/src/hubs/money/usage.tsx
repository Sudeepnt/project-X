/** Charging by use: what is counted, the use noted this month, and what it will come to on the 1st. */
import { ChevronLeft, ChevronRight, Gauge, Plus } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { Button, EmptyState, Field, Input, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatMoney, formatNumber } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { CustomerPicker, Notice, Pill } from "./parts";
import type { Contact, Meter, Receivables, UsageMonth, UsageRow } from "./types";
import { meterWord } from "./words";

const MONTH = { month: "long", year: "numeric" } as const;
const FULL_DATE = { day: "numeric", month: "long" } as const;

/** A short code the server keeps for each thing, made from its name: the person never has to think of one. */
const codeFrom = (name: string) =>
  `${
    name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 40) || "thing"
  }_${Math.random().toString(36).slice(2, 6)}`;

export function UsageTab({ bid, info }: { bid: string; info: Receivables }) {
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Meter | null>(null);
  const [noting, setNoting] = useState(false);
  const [month, setMonth] = useState<string | null>(null);
  const meters = useApi<{ items: Meter[] }>(bpath(bid, "/finance/usage/meters"));
  const used = useApi<UsageMonth>(bpath(bid, `/finance/usage${month ? `?month=${month}` : ""}`));
  const active = (meters.data?.items ?? []).filter((m) => m.status === "active");

  const meterColumns: Column<Meter>[] = [
    { header: "What", cell: (m) => <span className="font-medium">{m.name}</span> },
    {
      header: "Price",
      align: "right",
      cell: (m) => `${formatMoney(m.unit_price_minor, m.currency)} per ${m.unit}`,
    },
    { header: "Free each month", align: "right", cell: (m) => formatNumber(m.included_units) },
    { header: "Noted this month", align: "right", cell: (m) => formatNumber(m.used_this_month) },
    { header: "Status", cell: (m) => <Pill word={meterWord(m.status)} /> },
  ];
  const useColumns: Column<UsageRow>[] = [
    {
      header: "Customer",
      cell: (u) => (
        <span>
          <span className="font-medium">{u.customer_name ?? "A customer who is gone"}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">
            {u.meter_name} · per {u.unit}
          </span>
        </span>
      ),
    },
    { header: "Used", align: "right", cell: (u) => formatNumber(u.quantity) },
    { header: "Free", align: "right", wide: true, cell: (u) => formatNumber(u.included_units) },
    { header: "To invoice", align: "right", cell: (u) => formatNumber(u.billable_units) },
    { header: "Comes to, before tax", align: "right", cell: (u) => formatMoney(u.amount_minor, u.currency) },
    { header: "Last noted", wide: true, cell: (u) => formatDate(u.last_on) },
  ];

  return (
    <>
      <Notice>
        On the 1st of each month, last month's use becomes a draft invoice for each customer, and waits for your yes.
      </Notice>
      <Section
        title="What you charge for by use"
        subtitle="Things counted as they happen: an hour, a visit, a kilo beyond what is included."
        action={
          <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            Add one
          </Button>
        }
        flush
      >
        <Loaded query={meters} rows={2}>
          {(data) => (
            <DataTable
              label="Things charged by use"
              rows={data.items}
              columns={meterColumns}
              rowKey={(m) => m.id}
              onRowClick={setEditing}
              empty={
                <EmptyState
                  icon={<Gauge className="size-5" aria-hidden />}
                  title="Nothing is charged by use yet"
                  body="Add something you bill by how much was used. Then note the use as it happens; the invoices draft themselves."
                  action={
                    <Button variant="primary" onClick={() => setAdding(true)}>
                      New thing to charge for
                    </Button>
                  }
                />
              }
            />
          )}
        </Loaded>
      </Section>

      <Loaded query={used} rows={2}>
        {(u) => (
          <Section
            title={`Use in ${formatDate(u.starts_on, MONTH)}`}
            subtitle={
              u.is_current
                ? `So far. It becomes invoices on ${formatDate(u.invoiced_on, FULL_DATE)}.`
                : `It became invoices on ${formatDate(u.invoiced_on, FULL_DATE)}.`
            }
            action={
              <div className="flex flex-wrap items-center justify-end gap-2">
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label="The month before"
                  onClick={() => setMonth(u.previous_month)}
                >
                  <ChevronLeft className="size-4 rtl:rotate-180" aria-hidden />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label="The month after"
                  disabled={u.is_current}
                  onClick={() => setMonth(u.next_month)}
                >
                  <ChevronRight className="size-4 rtl:rotate-180" aria-hidden />
                </Button>
                <Button disabled={!active.length} onClick={() => setNoting(true)}>
                  Note some use
                </Button>
              </div>
            }
            flush
          >
            <DataTable
              label="Use this month"
              rows={u.items}
              columns={useColumns}
              rowKey={(r) => `${r.meter_id}:${r.contact_id}`}
              empty={
                <EmptyState
                  title="No use noted in this month"
                  body={
                    active.length
                      ? "Note use as it happens: which customer, what, and how many."
                      : "First add something to charge for, above."
                  }
                />
              }
            />
            {u.more ? (
              <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
                Only the most recent are shown here. Every customer's use is still invoiced.
              </p>
            ) : null}
          </Section>
        )}
      </Loaded>

      <MeterSheet bid={bid} info={info} open={adding} meter={null} onClose={() => setAdding(false)} />
      {editing ? <MeterSheet bid={bid} info={info} open meter={editing} onClose={() => setEditing(null)} /> : null}
      {noting ? <NoteUse bid={bid} meters={active} onClose={() => setNoting(false)} /> : null}
    </>
  );
}

/* ------------------------------------------------------------------ add or change a thing charged by use */

function MeterSheet({
  bid,
  info,
  open,
  meter,
  onClose,
}: {
  bid: string;
  info: Receivables;
  open: boolean;
  meter: Meter | null;
  onClose: () => void;
}) {
  const [name, setName] = useState(meter?.name ?? "");
  const [unit, setUnit] = useState(meter?.unit ?? "");
  const [price, setPrice] = useState<number | null>(meter?.unit_price_minor ?? null);
  const [free, setFree] = useState(String(meter?.included_units ?? 0));
  const invalidate = [bpath(bid, "/finance/usage")];
  const reset = () => {
    setName("");
    setUnit("");
    setPrice(null);
    setFree("0");
  };
  const body = { name: name.trim(), unit: unit.trim(), unit_price_minor: price, included_units: Number(free || "0") };
  const save = useAction(
    () =>
      meter
        ? api.put(bpath(bid, `/finance/usage/meters/${meter.id}`), body)
        : api.post(bpath(bid, "/finance/usage/meters"), { ...body, key: codeFrom(name) }),
    {
      invalidate,
      success: meter ? "Saved" : "Added",
      onSuccess: () => {
        if (!meter) reset();
        onClose();
      },
    },
  );
  const toggle = useAction(
    (status: "active" | "off") => api.put(bpath(bid, `/finance/usage/meters/${meter?.id}`), { status }),
    { invalidate, success: (m) => ((m as Meter).status === "off" ? "Stopped" : "Charging again"), onSuccess: onClose },
  );
  const stop = async () => {
    const yes = await ask({
      title: `Stop charging for "${meter?.name}"?`,
      body: "No more use can be noted for it, and use already noted this month is not invoiced. You can turn it back on.",
      confirmLabel: "Stop charging",
      destructive: true,
    });
    if (yes) toggle.mutate("off");
  };
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={meter ? "Change what you charge" : "New thing to charge for"}
      subtitle={
        meter
          ? "The price in place on the 1st is the one last month's use is invoiced at."
          : "Something you bill by how much was used."
      }
      submit={meter ? "Save" : "Add it"}
      pending={save.isPending}
      disabled={name.trim().length < 2 || !unit.trim() || price === null}
      onSubmit={() => save.mutate()}
    >
      <Field label="What it is" hint="Printed on the invoice line.">
        {(id) => <Input id={id} required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="Counted in" hint="One of them, in a word: hour, visit, kg.">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={30}
            className="w-40"
            value={unit}
            onChange={(e) => setUnit(e.target.value)}
          />
        )}
      </Field>
      <Field label="Price for one, before tax">
        {(id) => (
          <MoneyInput id={id} value={price} onChange={setPrice} currency={meter?.currency ?? info.currency} required />
        )}
      </Field>
      <Field label="How many are free each month" hint="For each customer. Only what goes beyond this is invoiced.">
        {(id) => (
          <Input
            id={id}
            inputMode="numeric"
            className="w-28 tabular"
            value={free}
            onChange={(e) => setFree(e.target.value.replace(/[^\d]/g, "").slice(0, 7))}
          />
        )}
      </Field>
      {meter ? (
        <div className="rounded-xl bg-muted px-4 py-3">
          {meter.status === "active" ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-foreground/80">No longer bill this?</p>
              <Button size="sm" loading={toggle.isPending} onClick={stop}>
                Stop charging for this
              </Button>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-foreground/80">It is stopped: no use can be noted for it.</p>
              <Button size="sm" loading={toggle.isPending} onClick={() => toggle.mutate("active")}>
                Charge for this again
              </Button>
            </div>
          )}
        </div>
      ) : null}
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ note some use */

function NoteUse({ bid, meters, onClose }: { bid: string; meters: Meter[]; onClose: () => void }) {
  const [meter, setMeter] = useState(meters[0]?.key ?? "");
  const [customer, setCustomer] = useState<Contact | null>(null);
  const [quantity, setQuantity] = useState("1");
  const [day, setDay] = useState("");
  // One key for this sheet: pressing the button twice never counts the same use twice.
  const [key] = useState(() => crypto.randomUUID());
  const chosen = meters.find((m) => m.key === meter);
  const save = useAction(
    () =>
      api.post<{ recorded: boolean }>(bpath(bid, "/finance/usage"), {
        meter,
        contact_id: customer?.id,
        quantity: Number(quantity),
        occurred_on: day || undefined,
        idempotency_key: key,
      }),
    {
      invalidate: [bpath(bid, "/finance/usage")],
      success: (r) => (r.recorded ? "Noted" : "That was already noted, so it was not counted again"),
      onSuccess: onClose,
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Note some use"
      subtitle="It is added up with the rest of the month and invoiced on the 1st."
      submit="Note it"
      pending={save.isPending}
      disabled={!customer || !meter || !/^\d+$/.test(quantity) || Number(quantity) < 1}
      onSubmit={() => save.mutate()}
    >
      <Field label="What was used">
        {(id) => (
          <Select id={id} value={meter} onChange={(e) => setMeter(e.target.value)}>
            {meters.map((m) => (
              <option key={m.id} value={m.key}>
                {m.name}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <CustomerPicker bid={bid} value={customer} onChange={setCustomer} hint="Who used it. It goes on their invoice." />
      <Field label="How many" hint={chosen ? `Counted in ${chosen.unit}.` : undefined}>
        {(id) => (
          <Input
            id={id}
            inputMode="numeric"
            className="w-28 tabular"
            value={quantity}
            onChange={(e) => setQuantity(e.target.value.replace(/[^\d]/g, "").slice(0, 7))}
          />
        )}
      </Field>
      <Field label="Day" hint="Leave empty for today.">
        {(id) => <Input id={id} type="date" value={day} onChange={(e) => setDay(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}
