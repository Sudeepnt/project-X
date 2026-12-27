/** Book something: a meeting, or time kept for your own work. People are emailed only after a yes. */
import { Plus, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet } from "@/components/kit";
import { Button, Field, Input, Select, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { nameFor } from "@/lib/contact";
import { bpath, gpath, useAction, useApi } from "@/lib/queries";
import { Chips, calendarPaths, FreeTimes, Notice } from "./parts";
import { dayOf, localStamp, minutesBetween, today, toMinutes, wall } from "./time";
import type { CalEvent, ContactLite, EventStart, Hours, Person } from "./types";
import { EVENT_KINDS, eventKind, lengthLabel, waitsForYes, yoursToTell } from "./words";

const LENGTHS = [15, 30, 45, 60, 90, 120];
const WARN: { value: number; label: string }[] = [
  { value: 10, label: "10 minutes before" },
  { value: 60, label: "1 hour before" },
  { value: 1440, label: "1 day before" },
  { value: 10080, label: "1 week before" },
];

/** True when this wall-clock time on the business's clock is already behind us. */
export function hasPassed(day: string, time: string, zone: string): boolean {
  if (!day || !time) return false;
  const now = wall(new Date(), zone);
  return localStamp(day, time) < localStamp(now.day, now.time);
}

export function EventForm({
  bid,
  zone,
  start,
  onClose,
  onSaved,
}: {
  bid: string;
  zone: string;
  /** What to start from; null keeps the form shut. */
  start: EventStart | null;
  onClose: () => void;
  onSaved: (e: CalEvent) => void;
}) {
  if (!start) return null;
  return <OpenForm bid={bid} zone={zone} start={start} onClose={onClose} onSaved={onSaved} />;
}

function OpenForm({
  bid,
  zone,
  start,
  onClose,
  onSaved,
}: {
  bid: string;
  zone: string;
  start: EventStart;
  onClose: () => void;
  onSaved: (e: CalEvent) => void;
}) {
  const hours = useApi<Hours>(bpath(bid, "/calendar/settings"));
  const copy = start.copy;
  const copied = copy ? Math.max(minutesBetween(copy.starts_at, copy.ends_at), 5) : undefined;
  const [title, setTitle] = useState(copy?.title ?? "");
  const [day, setDay] = useState(start.day ?? "");
  const [time, setTime] = useState(start.time ?? "");
  const [length, setLength] = useState<string>(String(start.minutes ?? copied ?? ""));
  const [endTime, setEndTime] = useState("");
  const [kind, setKind] = useState(copy?.kind ?? "meeting");
  const [where, setWhere] = useState(copy?.location ?? "");
  const [notes, setNotes] = useState(copy?.description ?? "");
  const [people, setPeople] = useState<Person[]>(copy?.attendees.map((p) => ({ ...p })) ?? []);
  const [contact, setContact] = useState<ContactLite | null>(null);
  const [warn, setWarn] = useState<number[]>([]);
  const [finding, setFinding] = useState(false);
  const [picking, setPicking] = useState(false);

  // The usual meeting length comes from the business's own settings once they are read.
  const usual = hours.data?.default_duration_minutes;
  useEffect(() => {
    if (usual) setLength((l) => l || String(usual));
  }, [usual]);

  const minutes =
    length === "end" ? (time && endTime ? toMinutes(endTime) - toMinutes(time) : 0) : Number(length || usual || 30);
  const lengths = [
    ...new Set([...LENGTHS, ...(usual ? [usual] : []), ...(Number(length) ? [Number(length)] : [])]),
  ].sort((a, b) => a - b);
  const endsBeforeStart = length === "end" && !!time && !!endTime && minutes <= 0;
  const invited = people.filter((p) => p.email.trim());

  const body = (allowOverlap: boolean) => ({
    title: title.trim(),
    starts_at: localStamp(day, time),
    ...(length === "end" ? { ends_at: localStamp(day, endTime) } : { duration_minutes: minutes }),
    description: notes.trim(),
    location: where.trim() || null,
    kind,
    attendees: invited.map((p) => ({ email: p.email.trim(), name: p.name?.trim() || null })),
    ...(contact ? { contact_id: contact.id } : {}),
    ...(warn.length ? { remind_before_minutes: warn } : {}),
    ...(allowOverlap ? { allow_overlap: true } : {}),
  });
  const save = useAction(
    (allowOverlap: boolean) => api.post<CalEvent>(bpath(bid, "/calendar/events"), body(allowOverlap)),
    {
      invalidate: calendarPaths(bid),
      success: (e) =>
        waitsForYes(e)
          ? "Booked. The invitation goes out once you say yes."
          : yoursToTell(e)
            ? "Booked. Nobody is emailed: inviting them is yours to do."
            : "Booked",
      onSuccess: (e) => {
        onClose();
        onSaved(e);
      },
    },
  );
  const taken = save.error instanceof ApiError && save.error.code === "slot_taken" ? save.error : null;
  const ready = !!title.trim() && !!day && !!time && (length !== "end" || (!!endTime && !endsBeforeStart));

  return (
    <FormSheet
      open
      onClose={onClose}
      title={copy ? "Book it again" : "New event"}
      subtitle="It goes on your calendar at once. Nobody you add is emailed without your yes."
      submit="Book it"
      pending={save.isPending}
      disabled={!ready}
      onSubmit={() => save.mutate(false)}
    >
      <Field label="What is it">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={200}
            autoFocus
            placeholder="Tasting session with a new customer"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        )}
      </Field>

      <div className="grid grid-cols-2 gap-3">
        <Field label="Day">
          {(id) => <Input id={id} type="date" required value={day} onChange={(e) => setDay(e.target.value)} />}
        </Field>
        <Field label="Starts at">
          {(id) => <Input id={id} type="time" required value={time} onChange={(e) => setTime(e.target.value)} />}
        </Field>
        <Field label="How long">
          {(id) => (
            <Select id={id} value={length} onChange={(e) => setLength(e.target.value)}>
              {lengths.map((m) => (
                <option key={m} value={m}>
                  {lengthLabel(m)}
                </option>
              ))}
              <option value="end">Pick when it ends</option>
            </Select>
          )}
        </Field>
        {length === "end" ? (
          <Field label="Ends at" error={endsBeforeStart ? "It must end after it starts." : null}>
            {(id) => (
              <Input id={id} type="time" required value={endTime} onChange={(e) => setEndTime(e.target.value)} />
            )}
          </Field>
        ) : null}
      </div>
      {hasPassed(day, time, zone) ? (
        <Notice tone="warning">
          This time has already passed. You can still save it, as a record of what happened.
        </Notice>
      ) : null}
      <div>
        <Button size="sm" variant="plain" onClick={() => setFinding((f) => !f)} aria-expanded={finding}>
          {finding ? "Hide the free times" : "Find a free time"}
        </Button>
        {finding ? (
          <div className="mt-2 rounded-xl bg-muted p-3">
            <FreeTimes
              bid={bid}
              zone={zone}
              minutes={minutes > 0 ? minutes : (usual ?? 30)}
              from={day && day >= today(zone) ? day : undefined}
              onPick={(s) => {
                const w = wall(s.starts_at, zone);
                setDay(w.day);
                setTime(w.time);
                if (length === "end") setEndTime(wall(s.ends_at, zone).time);
                setFinding(false);
              }}
            />
          </div>
        ) : null}
      </div>
      {taken ? (
        <Notice tone="warning">
          <p className="font-medium">That time is taken.</p>
          <p className="mt-0.5">Something else is already booked then. Pick another time, or book it anyway.</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button size="sm" onClick={() => setFinding(true)}>
              Pick another time
            </Button>
            <Button size="sm" loading={save.isPending} onClick={() => save.mutate(true)}>
              Book it anyway
            </Button>
          </div>
        </Notice>
      ) : null}

      <Field label="Kind">
        {(id) => (
          <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
            {[...new Set([...EVENT_KINDS, kind])].map((k) => (
              <option key={k} value={k}>
                {eventKind(k)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Where" hint="A place, a phone number or a video link. Leave empty if it does not matter.">
        {(id) => <Input id={id} maxLength={300} value={where} onChange={(e) => setWhere(e.target.value)} />}
      </Field>

      <fieldset className="space-y-2">
        <legend className="text-[13px] font-medium text-foreground/80">Who is coming</legend>
        <p className="text-[13px] text-muted-foreground">Nobody is emailed an invitation without your yes.</p>
        <PeopleRows people={people} onChange={setPeople} />
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            disabled={people.length >= 50}
            onClick={() => setPeople([...people, { email: "", name: "" }])}
          >
            Add a person
          </Button>
          <Button
            size="sm"
            variant="ghost"
            icon={<Search className="size-4" aria-hidden />}
            aria-expanded={picking}
            onClick={() => setPicking((x) => !x)}
          >
            Pick from your contacts
          </Button>
        </div>
        {picking ? (
          <ContactSearch
            bid={bid}
            onPick={(c) => {
              if (c.email && !people.some((p) => p.email.toLowerCase() === c.email?.toLowerCase()))
                setPeople([
                  ...people.filter((p) => p.email.trim()),
                  { email: c.email, name: c.name ?? c.company ?? "" },
                ]);
              setContact((old) => old ?? c);
              setPicking(false);
            }}
          />
        ) : null}
        {contact ? (
          <p className="flex flex-wrap items-center gap-x-2 text-[13px] text-foreground/80">
            <span>
              Kept with your contact <span className="font-medium">{contactName(contact)}</span>.
            </span>
            <Button size="sm" variant="plain" onClick={() => setContact(null)}>
              Do not link it
            </Button>
          </p>
        ) : null}
      </fieldset>

      <Field label="Notes" hint={invited.length ? "The people you invite see these." : undefined}>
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

      <div className="space-y-1.5">
        <p className="text-[13px] font-medium text-foreground/80">Remind me</p>
        <Chips label="Remind me" options={WARN} value={warn} onChange={setWarn} max={5} />
        <p className="text-[13px] text-muted-foreground">
          Pick none for the usual: a day before and 15 minutes before.
        </p>
      </div>
    </FormSheet>
  );
}

/** Each person on an event, by email, with a way to take them off. */
export function PeopleRows({ people, onChange }: { people: Person[]; onChange: (people: Person[]) => void }) {
  return (
    <>
      {people.map((p, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: rows have no id of their own and are edited in place
        <div key={i} className="flex items-center gap-2">
          <Input
            type="email"
            required
            maxLength={200}
            aria-label={`Email of person ${i + 1}`}
            placeholder="name@their-business.com"
            className="min-w-0 flex-[3]"
            value={p.email}
            onChange={(e) => onChange(people.map((x, j) => (j === i ? { ...x, email: e.target.value } : x)))}
          />
          <Input
            maxLength={120}
            aria-label={`Name of person ${i + 1}`}
            placeholder="Their name"
            className="min-w-0 flex-[2]"
            value={p.name ?? ""}
            onChange={(e) => onChange(people.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))}
          />
          <Button
            size="icon"
            variant="ghost"
            aria-label={`Remove person ${i + 1}`}
            onClick={() => onChange(people.filter((_, j) => j !== i))}
          >
            <X className="size-4" aria-hidden />
          </Button>
        </div>
      ))}
    </>
  );
}

const contactName = (c: ContactLite): string => nameFor(c, "A contact without a name");

/** Find one of the business's contacts by typing. */
function ContactSearch({ bid, onPick }: { bid: string; onPick: (c: ContactLite) => void }) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 250);
    return () => clearTimeout(t);
  }, [text]);
  const found = useApi<{ items: ContactLite[] }>(
    gpath(bid, `/contacts?limit=6${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  );
  return (
    <div className="rounded-xl bg-muted p-3">
      <Input
        aria-label="Find a contact"
        placeholder="Type a name or an email"
        autoComplete="off"
        autoFocus
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.preventDefault();
        }}
      />
      <ul className="mt-2 divide-y divide-border overflow-hidden rounded-lg bg-card ring-1 ring-border">
        {(found.data?.items ?? []).map((c) => (
          <li key={c.id}>
            <button
              type="button"
              className="block w-full px-3 py-2 text-start hover:bg-muted focus-visible:bg-muted focus-visible:outline-none"
              onClick={() => onPick(c)}
            >
              <span className="block truncate text-sm font-medium">{contactName(c)}</span>
              <span className="block truncate text-[13px] text-muted-foreground">
                {c.email ?? "No email, so they cannot be invited"}
              </span>
            </button>
          </li>
        ))}
        {found.data && !found.data.items.length ? (
          <li className="px-3 py-2 text-[13px] text-muted-foreground">Nobody by that name in your contacts.</li>
        ) : null}
        {found.error ? (
          <li className="px-3 py-2 text-[13px] text-muted-foreground">Your contacts could not be read.</li>
        ) : null}
      </ul>
    </div>
  );
}

/** The day and time a new event starts from when it is opened on a moment the server sent. */
export const startAt = (moment: string, zone: string, minutes?: number): EventStart => ({
  day: dayOf(moment, zone),
  time: wall(moment, zone).time,
  minutes,
});
