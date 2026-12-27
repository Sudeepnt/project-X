/** Suppliers, investors and others worth a call now and then, with a nudge when it is time. */
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet, Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { ownRecord } from "./links";
import { Go, PersonPicker } from "./parts";
import type { KeepInTouch, Person } from "./types";
import { KEEP_KINDS, keepKind } from "./words";

const DAY = 86_400_000;
const isDue = (p: KeepInTouch) =>
  !!p.cadence_days &&
  (!p.last_contact_at || Date.now() - new Date(p.last_contact_at).getTime() >= p.cadence_days * DAY);

export function KeepInTouchCard({ bid }: { bid: string }) {
  const path = bpath(bid, "/network/partners");
  const list = useApi<{ items: KeepInTouch[] }>(path);
  const [adding, setAdding] = useState(false);
  const spoke = useAction((id: string) => api.post(`${path}/${id}/touched`), {
    invalidate: [path, bpath(bid, "/reminders")],
    success: "Noted. You spoke today.",
  });
  // Those who are due come first; the rest stay in the order of their names.
  const rows = [...(list.data?.items ?? [])].sort((a, b) => Number(isDue(b)) - Number(isDue(a)));
  return (
    <Section
      title="People to keep in touch with"
      subtitle="Suppliers, investors, advisers and others who are good to know."
      action={
        <Button size="sm" onClick={() => setAdding(true)} icon={<Plus className="size-4" aria-hidden />}>
          Add someone
        </Button>
      }
      flush
    >
      <Loaded query={list} rows={2}>
        {() =>
          rows.length ? (
            <ul className="divide-y divide-border border-t border-border">
              {rows.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3">
                  <div className="min-w-0 flex-1 basis-60">
                    <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                      {p.contact_id ? <Go to={ownRecord(bid, p.contact_id)}>{p.name}</Go> : p.name}
                      {isDue(p) ? <Badge tone="warning">Time to call</Badge> : null}
                    </p>
                    <p className="text-[13px] text-foreground/80">
                      {[
                        keepKind(p.kind),
                        p.last_contact_at ? `Last spoke ${timeAgo(p.last_contact_at)}` : "No call noted yet",
                        p.cadence_days ? `Every ${p.cadence_days} days` : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                    {p.notes ? <p className="mt-0.5 text-[13px] text-muted-foreground">{p.notes}</p> : null}
                  </div>
                  <Button size="sm" disabled={spoke.isPending} onClick={() => spoke.mutate(p.id)}>
                    I spoke to them
                  </Button>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              title="Nobody here yet"
              body="Add a supplier, an investor or an adviser and get a nudge when it is time to catch up."
              action={
                <Button variant="primary" onClick={() => setAdding(true)}>
                  Add someone
                </Button>
              }
            />
          )
        }
      </Loaded>
      <AddSomeone bid={bid} open={adding} onClose={() => setAdding(false)} />
    </Section>
  );
}

function AddSomeone({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState("supplier");
  const [days, setDays] = useState("30");
  const [notes, setNotes] = useState("");
  const [who, setWho] = useState<Person | null>(null);
  const [link, setLink] = useState(false);
  useEffect(() => {
    if (!open) return;
    setName("");
    setKind("supplier");
    setDays("30");
    setNotes("");
    setWho(null);
    setLink(false);
  }, [open]);
  const okDays = days === "" || (Number(days) >= 7 && Number(days) <= 365);
  const path = bpath(bid, "/network/partners");
  const save = useAction(
    () =>
      api.post(path, {
        name: name.trim(),
        kind,
        contact_id: who?.id,
        cadence_days: days ? Number(days) : undefined,
        notes: notes.trim(),
      }),
    { invalidate: [path, bpath(bid, "/reminders")], success: "Added", onSuccess: onClose },
  );
  return (
    <FormSheet
      open={open}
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
              {KEEP_KINDS.map(([k, label]) => (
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
      {link ? (
        <PersonPicker bid={bid} value={who} onChange={setWho} label="The person in your contacts" />
      ) : (
        <Button size="sm" variant="ghost" onClick={() => setLink(true)}>
          Tie to a person you know
        </Button>
      )}
    </FormSheet>
  );
}
