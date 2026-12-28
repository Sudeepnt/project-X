/** Trademarks, patents, designs, copyrights and domain names, with the day each must be renewed. */

import { Plus, Stamp } from "lucide-react";
import { useEffect, useState } from "react";
import { type Column, DataTable, FormSheet, Loaded, Section, useParam } from "@/components/kit";
import { HandHere } from "@/components/review";
import { Badge, Button, EmptyState, Field, Input, Segmented, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import { legalPaths, Notice, Pill, useDone } from "./parts";
import type { IpAsset } from "./types";
import { day, fromNow, IP_KINDS, ipKind, ipWord, today } from "./words";

export function IpTab({ bid }: { bid: string }) {
  const list = useApi<{ items: IpAsset[] }>(bpath(bid, "/legal/ip"));
  const [open] = useParam("open");
  const [editing, setEditing] = useState<IpAsset | "new" | null>(null);
  const [renewing, setRenewing] = useState<string | null>(null);
  const columns: Column<IpAsset>[] = [
    {
      header: "Name",
      cell: (a) => (
        <span className={a.id === open ? "rounded-md bg-accent px-1.5 py-0.5" : undefined}>
          <span className="font-medium break-all">{a.name}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">{ipKind(a.kind)}</span>
        </span>
      ),
    },
    { header: "Number", cell: (a) => <span className="whitespace-nowrap">{a.number || "—"}</span>, wide: true },
    {
      header: "Where",
      wide: true,
      cell: (a) => (
        <span>
          {a.jurisdiction || "—"}
          {a.classes?.length ? (
            <span className="block text-[13px] text-muted-foreground">
              {a.classes.length === 1 ? `Class ${a.classes[0]}` : `Classes ${a.classes.join(", ")}`}
            </span>
          ) : null}
        </span>
      ),
    },
    {
      header: "Status",
      cell: (a) => (
        <span className="inline-flex flex-wrap items-center gap-1.5">
          <Pill word={ipWord(a.status)} />
          {a.renewal_decision_id ? <Badge tone="warning">Renewal due</Badge> : null}
        </span>
      ),
    },
    {
      header: "Renew by",
      cell: (a) =>
        a.renewal_due ? (
          <span>
            <span className="tabular whitespace-nowrap">{day(a.renewal_due)}</span>
            <span className="block text-[13px] text-muted-foreground">{fromNow(a.renewal_due)}</span>
          </span>
        ) : (
          "No date"
        ),
    },
    {
      header: "",
      align: "right" as const,
      cell: (a) => (
        <span className="inline-flex flex-wrap justify-end gap-2">
          {a.renewal_decision_id ? (
            <Button size="sm" variant="primary" onClick={() => setRenewing(a.id)}>
              Mark as renewed
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" aria-label={`Change ${a.name}`} onClick={() => setEditing(a)}>
            Change
          </Button>
        </span>
      ),
    },
  ];
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setEditing("new")}>
      Add one
    </Button>
  );
  return (
    <>
      <Section
        title="Trademarks and domains"
        subtitle="What your business owns by registration. About three months before a renewal date it becomes a task, and you mark it renewed here."
        action={add}
        flush
      >
        <Loaded query={list} rows={3}>
          {(d) => (
            <>
              <DataTable
                label="Trademarks and domains"
                rows={d.items}
                columns={columns}
                rowKey={(a) => a.id}
                under={(a) => (a.renewal_decision_id ? <HandHere bid={bid} id={a.renewal_decision_id} /> : null)}
                empty={
                  <EmptyState
                    icon={<Stamp className="size-5" aria-hidden />}
                    title="Nothing listed yet"
                    body="List your trademarks, patents and domain names with their renewal dates. A lapsed one can be lost for good."
                    action={add}
                  />
                }
              />
              <Renewed bid={bid} asset={d.items.find((a) => a.id === renewing)} onClose={() => setRenewing(null)} />
            </>
          )}
        </Loaded>
      </Section>
      <IpForm bid={bid} who={editing} onClose={() => setEditing(null)} />
    </>
  );
}

/* ------------------------------------------------------------------ mark one renewed */

function Renewed({ bid, asset, onClose }: { bid: string; asset: IpAsset | undefined; onClose: () => void }) {
  const [date, setDate] = useState("");
  const done = useDone(bid, "Marked as renewed", () => {
    setDate("");
    onClose();
  });
  const early = !!date && date <= today();
  return (
    <FormSheet
      open={!!asset}
      onClose={onClose}
      title="Mark as renewed"
      subtitle={asset?.name}
      submit="Mark as renewed"
      pending={done.isPending}
      disabled={!date || early}
      onSubmit={() =>
        asset?.renewal_decision_id && done.mutate({ id: asset.renewal_decision_id, result: { new_renewal_due: date } })
      }
    >
      <Notice>
        Nothing is renewed from here. Renew it with the registry or the office first, then note the new date so the next
        reminder is right.
      </Notice>
      <Field
        label="Next renewal date"
        hint="The day it must be renewed again, from your receipt or certificate."
        error={early ? "The new date must be in the future." : null}
      >
        {(id) => <Input id={id} type="date" required value={date} onChange={(e) => setDate(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ add one, or change it */

const BLANK = { kind: "trademark", name: "", number: "", jurisdiction: "", classes: "", status: "registered", due: "" };

function IpForm({ bid, who, onClose }: { bid: string; who: IpAsset | "new" | null; onClose: () => void }) {
  const one = who && who !== "new" ? who : null;
  const [f, setF] = useState(BLANK);
  useEffect(() => {
    if (!who) return;
    setF(
      who === "new"
        ? BLANK
        : {
            kind: who.kind,
            name: who.name,
            number: who.number,
            jurisdiction: who.jurisdiction,
            classes: (who.classes ?? []).join(", "),
            status: who.status === "filed" ? "filed" : "registered",
            due: who.renewal_due ?? "",
          },
    );
  }, [who]);
  const set = (patch: Partial<typeof BLANK>) => setF((old) => ({ ...old, ...patch }));
  const classes = f.classes
    .split(/[,\s]+/)
    .map((c) => c.trim())
    .filter(Boolean);
  const tooMany = classes.length > 45;
  const path = bpath(bid, "/legal/ip");
  const remove = useAction(() => api.delete(`${path}/${one?.id}`), {
    invalidate: legalPaths(bid),
    success: "Taken off your list",
    onSuccess: onClose,
  });
  const save = useAction(
    () =>
      (one ? api.patch : api.post)(one ? `${path}/${one.id}` : path, {
        kind: f.kind,
        name: f.name.trim(),
        number: f.number.trim(),
        jurisdiction: f.jurisdiction.trim(),
        classes: f.kind === "trademark" ? classes.map((c) => (/^\d+$/.test(c) ? Number(c) : c)) : [],
        status: f.status,
        renewal_due: f.due || undefined,
      }),
    {
      invalidate: legalPaths(bid),
      success: one ? "Saved" : "Added",
      onSuccess: onClose,
    },
  );
  return (
    <FormSheet
      open={!!who}
      onClose={onClose}
      title={one ? one.name : "Add a trademark, patent or domain"}
      submit={one ? "Save changes" : "Add it"}
      pending={save.isPending}
      disabled={!f.name.trim() || tooMany}
      onSubmit={() => save.mutate()}
    >
      <Field label="What it is">
        {(id) => (
          <Select id={id} value={f.kind} onChange={(e) => set({ kind: e.target.value })}>
            {IP_KINDS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Name" hint={f.kind === "domain" ? "The address itself, such as yourbusiness.example" : undefined}>
        {(id) => (
          <Input id={id} required maxLength={200} value={f.name} onChange={(e) => set({ name: e.target.value })} />
        )}
      </Field>
      {f.kind !== "domain" ? (
        <>
          <Field label="Registration or application number" hint="You can leave this empty.">
            {(id) => (
              <Input id={id} maxLength={100} value={f.number} onChange={(e) => set({ number: e.target.value })} />
            )}
          </Field>
          <Field label="Country or office" hint="Where it is registered.">
            {(id) => (
              <Input
                id={id}
                maxLength={60}
                value={f.jurisdiction}
                onChange={(e) => set({ jurisdiction: e.target.value })}
              />
            )}
          </Field>
        </>
      ) : null}
      {f.kind === "trademark" ? (
        <Field
          label="Classes"
          hint="The class numbers on the registration, with commas between them."
          error={tooMany ? "No more than 45 classes." : null}
        >
          {(id) => (
            <Input id={id} placeholder="30, 43" value={f.classes} onChange={(e) => set({ classes: e.target.value })} />
          )}
        </Field>
      ) : null}
      <div>
        <p className="mb-1.5 text-[13px] font-medium text-foreground/80">Where it stands</p>
        <Segmented
          value={f.status}
          onChange={(v) => set({ status: v })}
          options={[
            { value: "registered", label: "Registered" },
            { value: "filed", label: "Applied for" },
          ]}
        />
      </div>
      <Field
        label="Renew by"
        hint="Leave empty if there is no date yet. With a date you are reminded about three months ahead."
      >
        {(id) => <Input id={id} type="date" value={f.due} onChange={(e) => set({ due: e.target.value })} />}
      </Field>
      {one ? (
        <Button
          size="sm"
          variant="plain"
          loading={remove.isPending}
          onClick={async () =>
            (await ask({
              title: `Take ${one.name} off your list?`,
              body: "Nothing is cancelled with the registry. You just stop being reminded here.",
              confirmLabel: "Take it off",
              destructive: true,
            })) && remove.mutate()
          }
        >
          Take it off the list
        </Button>
      ) : null}
    </FormSheet>
  );
}
