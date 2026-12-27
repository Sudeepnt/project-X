/** People and firms worth a call now and then, with a reminder when it is time. */
import { Plus } from "lucide-react";
import { useState } from "react";
import { FormSheet, Loaded, Section } from "@/components/kit";
import { Badge, Button, Field, Input, Select, Textarea } from "@/components/ui";
import { areaPath, recordPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Go } from "./parts";
import type { Partner } from "./types";
import { PARTNER_KINDS, partnerWord } from "./words";

const DAY = 86_400_000;
const isDue = (p: Partner) =>
  !!p.cadence_days &&
  (!p.last_contact_at || Date.now() - new Date(p.last_contact_at).getTime() >= p.cadence_days * DAY);

export function KeepInTouch({ bid }: { bid: string }) {
  const path = bpath(bid, "/network/partners");
  const list = useApi<{ items: Partner[] }>(path);
  const [adding, setAdding] = useState(false);
  const spoke = useAction((id: string) => api.post(`${path}/${id}/touched`), {
    invalidate: [path, bpath(bid, "/reminders")],
    success: "Noted. You spoke today.",
  });
  const add = (
    <Button onClick={() => setAdding(true)} icon={<Plus className="size-4" aria-hidden />}>
      Add someone
    </Button>
  );
  return (
    <Section
      title="Keep in touch"
      subtitle="Suppliers, investors, advisers and others who are good to know. The same list as in Sales, under Partners."
      flush
      action={add}
    >
      <Loaded query={list} rows={2}>
        {({ items }) =>
          items.length ? (
            <ul className="divide-y divide-border border-t border-border">
              {[...items]
                .sort((a, b) => Number(isDue(b)) - Number(isDue(a)))
                .map((p) => {
                  const contact = p.contact_id
                    ? (recordPath(bid, "contact", p.contact_id) ?? areaPath(bid, "audience", "people"))
                    : null;
                  return (
                    <li key={p.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3">
                      <div className="min-w-0 flex-1 basis-56">
                        <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                          {contact ? <Go to={contact}>{p.name}</Go> : p.name}
                          {isDue(p) ? <Badge tone="warning">Time to call</Badge> : null}
                        </p>
                        <p className="flex flex-wrap gap-x-3 text-[13px] text-foreground/80">
                          <span>{partnerWord(p.kind)}</span>
                          <span>
                            {p.last_contact_at ? `Last spoke ${timeAgo(p.last_contact_at)}` : "No call noted yet"}
                          </span>
                          {p.cadence_days ? <span>Every {p.cadence_days} days</span> : null}
                        </p>
                        {p.notes ? <p className="mt-0.5 text-[13px] text-muted-foreground">{p.notes}</p> : null}
                      </div>
                      <Button
                        size="sm"
                        aria-label={`I spoke to ${p.name}`}
                        disabled={spoke.isPending}
                        onClick={() => spoke.mutate(p.id)}
                      >
                        I spoke to them
                      </Button>
                    </li>
                  );
                })}
            </ul>
          ) : (
            <p className="border-t border-border px-5 py-4 text-sm text-muted-foreground">
              Nobody here yet. Add a supplier or an adviser and get a reminder when it is time to call.
            </p>
          )
        }
      </Loaded>
      {adding ? <AddSheet bid={bid} path={path} onClose={() => setAdding(false)} /> : null}
    </Section>
  );
}

function AddSheet({ bid, path, onClose }: { bid: string; path: string; onClose: () => void }) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState("supplier");
  const [days, setDays] = useState("30");
  const [notes, setNotes] = useState("");
  const okDays = days === "" || (Number(days) >= 7 && Number(days) <= 365);
  const save = useAction(
    () =>
      api.post(path, {
        name: name.trim(),
        kind,
        cadence_days: days ? Number(days) : undefined,
        notes: notes.trim(),
      }),
    { invalidate: [path, bpath(bid, "/reminders")], success: "Added", onSuccess: onClose },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Someone to keep in touch with"
      submit="Add them"
      pending={save.isPending}
      disabled={!name.trim() || !okDays}
      onSubmit={() => save.mutate()}
    >
      <Field label="Name">
        {(id) => <Input id={id} maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Who they are to you">
          {(id) => (
            <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
              {PARTNER_KINDS.map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field
          label="Remind me every … days"
          hint="Leave it empty for no reminders."
          error={okDays ? null : "A number of days from 7 to 365."}
        >
          {(id) => (
            <Input
              id={id}
              inputMode="numeric"
              className="tabular"
              value={days}
              onChange={(e) => setDays(e.target.value.replace(/[^\d]/g, "").slice(0, 3))}
            />
          )}
        </Field>
      </div>
      <Field label="Notes">
        {(id) => (
          <Textarea
            id={id}
            maxLength={5000}
            className="min-h-16"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
        )}
      </Field>
    </FormSheet>
  );
}
