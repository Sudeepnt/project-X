/** Equipment and software: what the business owns or rents, what it costs and who looks after it. */
import { Laptop, Plus } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Segmented, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDay, formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { officePaths, PersonSelect } from "./parts";
import type { Asset } from "./types";
import { ASSET_KINDS, assetKind, BILLING, perWord, today } from "./words";

const SOON = 30;
export const renewsSoon = (a: Asset): boolean =>
  a.status === "active" && !!a.renews_on && a.renews_on >= today() && a.renews_on <= today(SOON);

export function ThingsTab({ bid, currency, onOpen }: { bid: string; currency: string; onOpen: (id: string) => void }) {
  const list = useApi<{ items: Asset[] }>(bpath(bid, "/admin/assets"));
  const [show, setShow] = useState<"active" | "cancelled">("active");
  const [adding, setAdding] = useState(false);
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Add something
    </Button>
  );
  const columns: Column<Asset>[] = [
    {
      header: "What",
      cell: (a) => (
        <span>
          <span className="block font-medium break-words">{a.name}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">
            {a.vendor ? `${assetKind(a.kind)}, from ${a.vendor}` : assetKind(a.kind)}
          </span>
        </span>
      ),
    },
    {
      header: "Cost",
      cell: (a) =>
        a.cost_minor ? (
          <span className="tabular">
            {formatMoney(a.cost_minor, a.currency)} <span className="text-muted-foreground">{perWord(a.billing)}</span>
          </span>
        ) : (
          "—"
        ),
    },
    {
      header: "Renews",
      cell: (a) =>
        a.renews_on ? (
          <span className="tabular">
            {formatDay(a.renews_on)} {renewsSoon(a) ? <Badge tone="warning">Soon</Badge> : null}
          </span>
        ) : (
          "—"
        ),
    },
    { header: "Seats", cell: (a) => a.seats ?? "—", wide: true },
    {
      header: "Looked after by",
      cell: (a) =>
        a.owner_name ? (
          <span>
            {a.owner_name} {a.owner_left ? <Badge tone="critical">Has left or is leaving</Badge> : null}
          </span>
        ) : (
          <span className="text-muted-foreground">Nobody yet</span>
        ),
    },
  ];
  return (
    <>
      <Section
        title="Equipment and software"
        subtitle="Everything the business owns or pays for, so nothing renews by surprise and nothing goes missing."
        action={add}
        flush
      >
        <Loaded query={list} rows={4}>
          {(d) => {
            const gone = d.items.filter((a) => a.status !== "active");
            const rows = show === "active" ? d.items.filter((a) => a.status === "active") : gone;
            return (
              <>
                {gone.length ? (
                  <div className="px-5 pb-3">
                    <Segmented
                      value={show}
                      onChange={setShow}
                      options={[
                        { value: "active", label: "In use" },
                        { value: "cancelled", label: "No longer used" },
                      ]}
                    />
                  </div>
                ) : null}
                <DataTable
                  label="Equipment and software"
                  rows={rows}
                  columns={columns}
                  rowKey={(a) => a.id}
                  onRowClick={(a) => onOpen(a.id)}
                  empty={
                    show === "active" ? (
                      <EmptyState
                        icon={<Laptop className="size-5" aria-hidden />}
                        title="Nothing on the list yet"
                        body="Add the laptop, the till, the apps you pay for and your web address. You'll hear before each one renews."
                        action={add}
                      />
                    ) : (
                      <EmptyState title="Nothing here" body="Things you stop using are kept here." />
                    )
                  }
                />
              </>
            );
          }}
        </Loaded>
      </Section>
      {adding ? <ThingForm bid={bid} currency={currency} onClose={() => setAdding(false)} /> : null}
    </>
  );
}

const start = (a?: Asset) => ({
  kind: a?.kind ?? "device",
  name: a?.name ?? "",
  vendor: a?.vendor ?? "",
  cost: a ? a.cost_minor : (null as number | null),
  billing: a?.billing ?? "once",
  renews_on: a?.renews_on ?? "",
  seats: a?.seats == null ? "" : String(a.seats),
  owner: a?.owner_employee_id ?? "",
});

/** Add something new, or change what is on the list (then `thing` is given). */
export function ThingForm({
  bid,
  currency,
  thing,
  onClose,
}: {
  bid: string;
  currency: string;
  thing?: Asset;
  onClose: () => void;
}) {
  const [f, setF] = useState(() => start(thing));
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const renews = f.billing !== "once" || !!f.renews_on;
  const save = useAction(
    () => {
      const body = {
        name: f.name.trim(),
        vendor: f.vendor.trim(),
        cost_minor: f.cost ?? 0,
        billing: f.billing,
        renews_on: f.renews_on || null,
        seats: f.kind === "software" && f.seats ? Number(f.seats) : null,
        owner_employee_id: f.owner || null,
      };
      return thing
        ? api.patch(bpath(bid, `/admin/assets/${thing.id}`), body)
        : api.post(bpath(bid, "/admin/assets"), { kind: f.kind, ...body });
    },
    { invalidate: officePaths(bid), success: thing ? "Saved" : "Added to the list", onSuccess: onClose },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title={thing ? `Change ${thing.name}` : "Add something"}
      subtitle={thing ? undefined : "Equipment, an app you pay for, a web address: anything worth keeping track of."}
      submit={thing ? "Save" : "Add to the list"}
      pending={save.isPending}
      disabled={!f.name.trim()}
      onSubmit={() => save.mutate()}
    >
      {thing ? null : (
        <Field label="What kind of thing is it?">
          {(id) => (
            <Select
              id={id}
              value={f.kind}
              onChange={(e) => set({ kind: e.target.value, billing: e.target.value === "device" ? "once" : "yearly" })}
            >
              {ASSET_KINDS.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      <Field label="Name">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={200}
            placeholder={f.kind === "software" ? "Team chat" : "Front counter tablet"}
            value={f.name}
            onChange={(e) => set({ name: e.target.value })}
          />
        )}
      </Field>
      <Field label="Bought from" hint="You can leave this empty.">
        {(id) => <Input id={id} maxLength={120} value={f.vendor} onChange={(e) => set({ vendor: e.target.value })} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="What it costs">
          {(id) => (
            <MoneyInput
              id={id}
              currency={thing?.currency ?? currency}
              value={f.cost}
              onChange={(cost) => set({ cost })}
            />
          )}
        </Field>
        <Field label="How it is paid">
          {(id) => (
            <Select id={id} value={f.billing} onChange={(e) => set({ billing: e.target.value })}>
              {BILLING.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <Field
        label={renews ? "Renews on" : "Runs out on"}
        hint={
          renews
            ? "You are told before this day. When it passes, the next one is filled in for you."
            : "Only if it has an end, such as a warranty."
        }
      >
        {(id) => <Input id={id} type="date" value={f.renews_on} onChange={(e) => set({ renews_on: e.target.value })} />}
      </Field>
      {f.kind === "software" ? (
        <Field
          label="How many seats you pay for"
          hint="One seat is one person who can use it. Before it renews, the seats nobody uses are pointed out."
        >
          {(id) => (
            <Input
              id={id}
              inputMode="numeric"
              className="tabular"
              value={f.seats}
              onChange={(e) => set({ seats: e.target.value.replace(/\D/g, "").slice(0, 5) })}
            />
          )}
        </Field>
      ) : null}
      <Field label="Who looks after it">
        {(id) => (
          <PersonSelect bid={bid} id={id} value={f.owner} onChange={(owner) => set({ owner })} none="Nobody yet" />
        )}
      </Field>
    </FormSheet>
  );
}
