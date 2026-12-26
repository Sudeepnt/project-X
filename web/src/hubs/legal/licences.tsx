/** Licences and registrations the business holds, each with the day it runs out. */
import { BadgeCheck, Plus } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, FormSheet, Loaded, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { sentence } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Go, hubPath, inRange, legalPaths, NumberInput } from "./parts";
import type { Licence } from "./types";
import { day, fromNow, isPast, today } from "./words";

function Runs({ l }: { l: Licence }) {
  const over = isPast(l.expires_on);
  return (
    <span>
      <span className="tabular">{day(l.expires_on)}</span>{" "}
      {over ? (
        <Badge tone="critical">Expired</Badge>
      ) : (
        <span className="text-[13px] text-muted">({fromNow(l.expires_on)})</span>
      )}
    </span>
  );
}

export function LicencesTab({ bid }: { bid: string }) {
  const list = useApi<{ items: Licence[] }>(bpath(bid, "/compliance/licences"));
  const [open] = useParam("open");
  const [adding, setAdding] = useState(false);
  const columns: Column<Licence>[] = [
    {
      header: "Licence",
      cell: (l) => (
        <span className={l.id === open ? "rounded-[6px] bg-accent-soft px-1.5 py-0.5" : undefined}>
          <span className="font-medium break-words">{l.name}</span>
          {l.status !== "active" ? <span className="ms-2 text-[13px] text-muted">{sentence(l.status)}</span> : null}
        </span>
      ),
    },
    { header: "Number", cell: (l) => l.number || "—" },
    { header: "Issued by", cell: (l) => l.authority || "—", wide: true },
    { header: "Runs out", cell: (l) => <Runs l={l} /> },
    {
      header: "Reminder",
      wide: true,
      cell: (l) => (l.lead_days ? (l.lead_days === 1 ? "1 day before" : `${l.lead_days} days before`) : "—"),
    },
  ];
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Add a licence
    </Button>
  );
  return (
    <>
      <Section
        title="Licences and registrations"
        subtitle="Before one runs out, renewing it shows up under Deadlines as a task. Mark it done there with the new expiry date."
        action={add}
        flush
      >
        <Loaded query={list} rows={3}>
          {(d) => (
            <>
              <DataTable
                label="Licences"
                rows={d.items}
                columns={columns}
                rowKey={(l) => l.id}
                empty={
                  <EmptyState
                    icon={<BadgeCheck className="size-5" aria-hidden />}
                    title="No licences yet"
                    body="Keep your licences and registrations here and you will be reminded before each one runs out."
                    action={add}
                  />
                }
              />
              {d.items.length ? (
                <p className="border-t border-hairline px-5 py-3 text-[13px] text-muted">
                  Renewed one?{" "}
                  <Go to={hubPath(bid)} search={{ tab: "deadlines" }}>
                    Mark it done under Deadlines
                  </Go>{" "}
                  and its date moves on.
                </p>
              ) : null}
            </>
          )}
        </Loaded>
      </Section>
      <AddLicence bid={bid} open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

const BLANK = { name: "", number: "", authority: "", expires_on: "", lead: "30" };

function AddLicence({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const [f, setF] = useState(BLANK);
  const set = (patch: Partial<typeof BLANK>) => setF((old) => ({ ...old, ...patch }));
  const gone = !!f.expires_on && f.expires_on < today();
  const ready = f.name.trim().length >= 2 && !!f.expires_on && inRange(f.lead, 1, 180);
  const save = useAction(
    () =>
      api.post(bpath(bid, "/compliance/licences"), {
        name: f.name.trim(),
        number: f.number.trim(),
        authority: f.authority.trim(),
        expires_on: f.expires_on,
        lead_days: Number(f.lead),
      }),
    {
      invalidate: legalPaths(bid),
      success: "Licence added. You will be reminded before it runs out.",
      onSuccess: () => {
        setF(BLANK);
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a licence"
      subtitle="A licence, permit or registration that runs out on a date."
      submit="Add licence"
      pending={save.isPending}
      disabled={!ready}
      onSubmit={() => save.mutate()}
    >
      <Field label="Name">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={200}
            placeholder="Food business licence"
            value={f.name}
            onChange={(e) => set({ name: e.target.value })}
          />
        )}
      </Field>
      <Field label="Number" hint="As printed on it. You can leave this empty.">
        {(id) => <Input id={id} maxLength={100} value={f.number} onChange={(e) => set({ number: e.target.value })} />}
      </Field>
      <Field label="Issued by" hint="The office or body that gave it.">
        {(id) => (
          <Input id={id} maxLength={200} value={f.authority} onChange={(e) => set({ authority: e.target.value })} />
        )}
      </Field>
      <Field label="Runs out on" hint={gone ? "This date has passed. It will be listed as expired." : undefined}>
        {(id) => (
          <Input
            id={id}
            type="date"
            required
            value={f.expires_on}
            onChange={(e) => set({ expires_on: e.target.value })}
          />
        )}
      </Field>
      <Field
        label="Remind me this many days before"
        error={f.lead !== "" && !inRange(f.lead, 1, 180) ? "Between 1 and 180 days." : null}
      >
        {(id) => <NumberInput id={id} min={1} max={180} value={f.lead} onChange={(v) => set({ lead: v })} />}
      </Field>
    </FormSheet>
  );
}
