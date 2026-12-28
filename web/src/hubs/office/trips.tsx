/** Work trips: asked for with a budget, approved, then added up against what was really spent. */

import { Plane, Plus } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDay, formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { officePaths, PersonSelect, Pill } from "./parts";
import type { Trip } from "./types";
import { tripWord, waits } from "./words";

const range = (t: Trip) =>
  t.start_date === t.end_date
    ? formatDay(t.start_date)
    : `${formatDay(t.start_date, { year: undefined })} to ${formatDay(t.end_date)}`;

export function TripsTab({ bid, currency, onOpen }: { bid: string; currency: string; onOpen: (id: string) => void }) {
  const list = useApi<{ items: Trip[] }>(bpath(bid, "/admin/trips"));
  const [adding, setAdding] = useState(false);
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Plan a trip
    </Button>
  );
  const columns: Column<Trip>[] = [
    {
      header: "Where",
      cell: (t) => (
        <span>
          <span className="block font-medium break-words">{t.destination}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">
            {t.employee_name ?? "Someone no longer listed"}
          </span>
        </span>
      ),
    },
    { header: "When", cell: (t) => <span className="tabular">{range(t)}</span> },
    { header: "Budget", cell: (t) => <span className="tabular">{formatMoney(t.budget_minor, t.currency)}</span> },
    {
      header: "Spent",
      cell: (t) =>
        t.spent_minor == null ? (
          "—"
        ) : (
          <span className={t.spent_minor > t.budget_minor ? "text-destructive tabular" : "tabular"}>
            {formatMoney(t.spent_minor, t.currency)}
          </span>
        ),
    },
    { header: "Where it stands", cell: (t) => <Pill word={tripWord(t)} /> },
  ];
  return (
    <>
      <Section
        title="Work trips"
        subtitle="Say who goes where and what it may cost. Once you say yes, it is put on the calendar."
        action={add}
        flush
      >
        <Loaded query={list} rows={3}>
          {(d) => (
            <DataTable
              label="Trips"
              rows={d.items}
              columns={columns}
              rowKey={(t) => t.id}
              under={(t) => (waits(t) && t.decision_id ? <CardHere bid={bid} id={t.decision_id} /> : null)}
              onRowClick={(t) => onOpen(t.id)}
              empty={
                <EmptyState
                  icon={<Plane className="size-5" aria-hidden />}
                  title="No trips yet"
                  body="Plan a visit to a supplier, a fair or a customer with a budget, and see afterwards what it really cost."
                  action={add}
                />
              }
            />
          )}
        </Loaded>
      </Section>
      {adding ? <TripForm bid={bid} currency={currency} onClose={() => setAdding(false)} onMade={onOpen} /> : null}
    </>
  );
}

function TripForm({
  bid,
  currency,
  onClose,
  onMade,
}: {
  bid: string;
  currency: string;
  onClose: () => void;
  onMade: (id: string) => void;
}) {
  const [f, setF] = useState({ who: "", where: "", why: "", from: "", to: "" });
  const [budget, setBudget] = useState<number | null>(null);
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const backwards = !!f.from && !!f.to && f.to < f.from;
  const ready =
    !!f.who && f.where.trim().length > 1 && f.why.trim().length > 1 && !!f.from && !!f.to && !backwards && !!budget;
  const save = useAction(
    () =>
      api.post<{ id: string }>(bpath(bid, "/admin/trips"), {
        employee_id: f.who,
        destination: f.where.trim(),
        purpose: f.why.trim(),
        start_date: f.from,
        end_date: f.to,
        budget_minor: budget,
      }),
    {
      invalidate: officePaths(bid),
      success: "Asked. It waits for a yes.",
      onSuccess: (t) => {
        onClose();
        onMade(t.id);
      },
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Plan a trip"
      subtitle="It waits for a yes before it counts. Nothing is booked for you."
      submit="Ask for this trip"
      pending={save.isPending}
      disabled={!ready}
      onSubmit={() => save.mutate()}
    >
      <Field label="Who is going?">
        {(id) => <PersonSelect bid={bid} id={id} value={f.who} onChange={(who) => set({ who })} />}
      </Field>
      <Field label="Where to?">
        {(id) => <Input id={id} maxLength={200} value={f.where} onChange={(e) => set({ where: e.target.value })} />}
      </Field>
      <Field label="What for?">
        {(id) => (
          <Input
            id={id}
            maxLength={500}
            placeholder="Meet two growers and taste the new harvest"
            value={f.why}
            onChange={(e) => set({ why: e.target.value })}
          />
        )}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="First day">
          {(id) => (
            <Input
              id={id}
              type="date"
              value={f.from}
              onChange={(e) => set({ from: e.target.value, to: f.to || e.target.value })}
            />
          )}
        </Field>
        <Field label="Last day" error={backwards ? "The trip ends before it starts." : null}>
          {(id) => (
            <Input id={id} type="date" min={f.from} value={f.to} onChange={(e) => set({ to: e.target.value })} />
          )}
        </Field>
      </div>
      <Field label="What it may cost in all" hint="Travel, a place to stay and meals together.">
        {(id) => <MoneyInput id={id} currency={currency} value={budget} onChange={setBudget} />}
      </Field>
    </FormSheet>
  );
}
