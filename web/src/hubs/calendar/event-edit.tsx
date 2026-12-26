/** Change what an event says and who is coming. The time has its own form, because it can clash with something. */
import { Plus } from "lucide-react";
import { useState } from "react";
import { Button, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction } from "@/lib/queries";
import { PeopleRows } from "./event-form";
import { calendarPaths, Notice } from "./parts";
import type { CalEvent, Person } from "./types";
import { EVENT_KINDS, eventKind, waitsForYes, yoursToTell } from "./words";

export function EditForm({ bid, e, onClose }: { bid: string; e: CalEvent; onClose: () => void }) {
  const [f, setF] = useState({ title: e.title, kind: e.kind, where: e.location ?? "", notes: e.description });
  const [people, setPeople] = useState<Person[]>(e.attendees);
  const kept = people.filter((p) => p.email.trim());
  const off = e.invited && e.attendees.some((a) => !kept.some((p) => p.email === a.email));
  const save = useAction(
    () =>
      api.patch<CalEvent>(bpath(bid, `/calendar/events/${e.id}`), {
        title: f.title.trim(),
        kind: f.kind,
        location: f.where.trim() || null,
        description: f.notes,
        attendees: kept.map((p) => ({ email: p.email.trim(), name: p.name?.trim() || null })),
      }),
    {
      invalidate: calendarPaths(bid),
      success: (r) =>
        waitsForYes(r)
          ? "Saved. The people invited are told once you say yes."
          : yoursToTell(r)
            ? "Saved. Telling the people invited is yours to do."
            : "Saved",
      onSuccess: onClose,
    },
  );
  return (
    <form
      className="space-y-3 rounded-[14px] bg-fill-2 p-4"
      onSubmit={(ev) => {
        ev.preventDefault();
        if (f.title.trim() && !save.isPending) save.mutate();
      }}
    >
      <p className="text-[15px] font-semibold">Change the details</p>
      <Field label="What it is">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={200}
            value={f.title}
            onChange={(ev) => setF({ ...f, title: ev.target.value })}
          />
        )}
      </Field>
      <Field label="Kind">
        {(id) => (
          <Select id={id} value={f.kind} onChange={(ev) => setF({ ...f, kind: ev.target.value })}>
            {[...new Set([...EVENT_KINDS, f.kind])].map((k) => (
              <option key={k} value={k}>
                {eventKind(k)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Where">
        {(id) => (
          <Input id={id} maxLength={300} value={f.where} onChange={(ev) => setF({ ...f, where: ev.target.value })} />
        )}
      </Field>
      <fieldset className="space-y-2">
        <legend className="text-[13px] font-medium text-text-2">Who is coming</legend>
        <PeopleRows people={people} onChange={setPeople} />
        <Button
          size="sm"
          icon={<Plus className="size-4" aria-hidden />}
          disabled={people.length >= 50}
          onClick={() => setPeople([...people, { email: "", name: "" }])}
        >
          Add a person
        </Button>
        {off ? (
          <Notice tone="warning">Someone you took off was already invited. We do not write to them; tell them.</Notice>
        ) : null}
      </fieldset>
      <Field label="Notes" hint={kept.length ? "The people you invite see these." : undefined}>
        {(id) => (
          <Textarea
            id={id}
            maxLength={5000}
            className="min-h-16"
            value={f.notes}
            onChange={(ev) => setF({ ...f, notes: ev.target.value })}
          />
        )}
      </Field>
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Leave it as it is
        </Button>
        <Button type="submit" variant="primary" loading={save.isPending} disabled={!f.title.trim()}>
          Save
        </Button>
      </div>
    </form>
  );
}
