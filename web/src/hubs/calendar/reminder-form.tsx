/** A reminder's fields, the sheet that adds one and the sheet that opens one. */
import { useState } from "react";
import { Facts, FormSheet, Loaded } from "@/components/kit";
import { Button, Field, Input, Select, Sheet, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Chips, calendarPaths, Notice, Pill } from "./parts";
import { laterChoices, useReminderActions } from "./reminder-actions";
import { dayLabel, dayName, dayOf, dayTimeLabel, localStamp, timeLabel, today, wall } from "./time";
import type { Reminder, ReminderStart } from "./types";
import {
  addedBy,
  IMPORTANCES,
  importanceWord,
  LEADS,
  leadLabel,
  REMINDER_KINDS,
  REPEATS,
  reminderKind,
  reminderStatus,
  repeatPick,
  repeatSays,
} from "./words";

/** Something for a whole day is kept at nine in the morning, so its warnings arrive in working hours. */
const ALL_DAY_AT = "09:00";

interface Draft {
  title: string;
  day: string;
  time: string;
  allDay: boolean;
  kind: string;
  importance: string;
  repeat: string;
  leads: number[];
  notes: string;
}

const fromReminder = (r: Reminder, zone: string): Draft => {
  const w = wall(r.due_at, zone);
  return {
    title: r.title,
    day: w.day,
    time: w.time,
    allDay: r.all_day,
    kind: r.kind,
    importance: r.importance,
    repeat: r.repeat,
    leads: [...r.notify_before_minutes],
    notes: r.notes,
  };
};
const dueOf = (d: Draft): string => localStamp(d.day, d.allDay ? ALL_DAY_AT : d.time || ALL_DAY_AT);

/** When a reminder is due, in the words of a list: "Tomorrow", or "Mon 28 Dec, 17:00". */
export function dueLabel(r: Pick<Reminder, "due_at" | "all_day">, zone: string): string {
  const day = dayName(dayOf(r.due_at, zone), zone);
  return r.all_day ? day : `${day}, ${timeLabel(r.due_at, zone)}`;
}

function Fields({
  d,
  set,
  fixedDay,
}: {
  d: Draft;
  set: (patch: Partial<Draft>) => void;
  /** The day belongs to an event, so it is not changed here. */
  fixedDay?: boolean;
}) {
  const leads = [...LEADS.map((l) => l.minutes), ...d.leads.filter((m) => !LEADS.some((l) => l.minutes === m))];
  return (
    <>
      {fixedDay ? null : (
        <>
          <Field label="What to remember">
            {(id) => (
              <Input
                id={id}
                required
                maxLength={200}
                placeholder="Renew the food safety licence"
                value={d.title}
                onChange={(e) => set({ title: e.target.value })}
              />
            )}
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Due on">
              {(id) => (
                <Input id={id} type="date" required value={d.day} onChange={(e) => set({ day: e.target.value })} />
              )}
            </Field>
            {d.allDay ? null : (
              <Field label="At">
                {(id) => (
                  <Input id={id} type="time" required value={d.time} onChange={(e) => set({ time: e.target.value })} />
                )}
              </Field>
            )}
          </div>
          <div className="flex items-center gap-3 text-sm">
            <Switch
              label="The day matters, not the hour"
              checked={d.allDay}
              onCheckedChange={(v) => set({ allDay: v, time: v ? d.time : d.time || ALL_DAY_AT })}
            />
            <span>The day matters, not the hour</span>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Kind">
              {(id) => (
                <Select id={id} value={d.kind} onChange={(e) => set({ kind: e.target.value })}>
                  {[...new Set([...REMINDER_KINDS, d.kind])].map((k) => (
                    <option key={k} value={k}>
                      {reminderKind(k)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Repeats">
              {(id) => (
                <Select id={id} value={d.repeat} onChange={(e) => set({ repeat: e.target.value })}>
                  {[...new Set([...REPEATS, d.repeat])].map((k) => (
                    <option key={k} value={k}>
                      {repeatPick(k)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          </div>
        </>
      )}
      <Field label="How important">
        {(id) => (
          <Select
            id={id}
            className="max-w-48"
            value={d.importance}
            onChange={(e) => set({ importance: e.target.value })}
          >
            {[...new Set([...IMPORTANCES, d.importance])].map((k) => (
              <option key={k} value={k}>
                {importanceWord(k)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <div className="space-y-1.5">
        <p className="text-[13px] font-medium text-foreground/80">Warn me</p>
        <Chips
          label="Warn me"
          options={leads.map((m) => ({ value: m, label: leadLabel(m) }))}
          value={d.leads}
          onChange={(v) => set({ leads: v })}
          max={5}
        />
        <p className="text-[13px] text-muted-foreground">
          Up to five. Pick none and we choose the usual for this kind: weeks ahead for a renewal, days ahead for a
          payment, at the time for a task.
        </p>
      </div>
      <Field label="Notes">
        {(id) => (
          <Textarea
            id={id}
            maxLength={4000}
            className="min-h-16"
            value={d.notes}
            onChange={(e) => set({ notes: e.target.value })}
          />
        )}
      </Field>
    </>
  );
}

/* ------------------------------------------------------------------ add one */

export function NewReminder({
  bid,
  zone,
  start,
  onClose,
}: {
  bid: string;
  zone: string;
  start: ReminderStart | null;
  onClose: () => void;
}) {
  if (!start) return null;
  return <NewReminderOpen bid={bid} zone={zone} start={start} onClose={onClose} />;
}

function NewReminderOpen({
  bid,
  zone,
  start,
  onClose,
}: {
  bid: string;
  zone: string;
  start: ReminderStart;
  onClose: () => void;
}) {
  const [d, setD] = useState<Draft>({
    title: start.title ?? "",
    day: "",
    time: ALL_DAY_AT,
    allDay: true,
    kind: "task",
    importance: "normal",
    repeat: "none",
    leads: [],
    notes: "",
  });
  const set = (patch: Partial<Draft>) => setD((old) => ({ ...old, ...patch }));
  const save = useAction(
    () =>
      api.post<Reminder>(bpath(bid, "/reminders"), {
        title: d.title.trim(),
        due_at: dueOf(d),
        kind: d.kind,
        notes: d.notes.trim(),
        importance: d.importance,
        all_day: d.allDay,
        repeat: d.repeat,
        ...(d.leads.length ? { notify_before_minutes: d.leads } : {}),
      }),
    {
      invalidate: calendarPaths(bid),
      success: (r) => `Saved. It is due on ${dayLabel(dayOf(r.due_at, zone))}.`,
      onSuccess: onClose,
    },
  );
  const now = today(zone);
  return (
    <FormSheet
      open
      onClose={onClose}
      title="New reminder"
      subtitle="You are told before it is due, in your notifications."
      submit="Save reminder"
      pending={save.isPending}
      disabled={!d.title.trim() || !d.day || (!d.allDay && !d.time)}
      onSubmit={() => save.mutate()}
    >
      {start.why ? <Notice>{start.why}</Notice> : null}
      <Fields d={d} set={set} />
      {d.day && d.day < now ? (
        <Notice tone="warning">This day has already passed, so it is saved as overdue and no warning is sent.</Notice>
      ) : null}
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ open one */

export function ReminderSheet({
  bid,
  zone,
  id,
  canEdit,
  onClose,
  onOpenEvent,
}: {
  bid: string;
  zone: string;
  id: string | undefined;
  canEdit: boolean;
  onClose: () => void;
  onOpenEvent: (eventId: string) => void;
}) {
  const query = useApi<Reminder>(id ? bpath(bid, `/reminders/${id}`) : null);
  const r = query.data;
  return (
    <Sheet
      open={!!id}
      onOpenChange={(o) => !o && onClose()}
      title={r?.title ?? "Reminder"}
      subtitle={r ? `Due ${dueLabel(r, zone)}` : undefined}
    >
      {id ? (
        <Loaded query={query}>
          {(reminder) => (
            <ReminderBody
              key={`${reminder.id}:${reminder.due_at}:${reminder.status}`}
              bid={bid}
              zone={zone}
              r={reminder}
              canEdit={canEdit}
              onClose={onClose}
              onOpenEvent={onOpenEvent}
            />
          )}
        </Loaded>
      ) : null}
    </Sheet>
  );
}

function ReminderBody({
  bid,
  zone,
  r,
  canEdit,
  onClose,
  onOpenEvent,
}: {
  bid: string;
  zone: string;
  r: Reminder;
  canEdit: boolean;
  onClose: () => void;
  onOpenEvent: (eventId: string) => void;
}) {
  const first = fromReminder(r, zone);
  const [d, setD] = useState<Draft>(first);
  const [asking, setAsking] = useState(false);
  const set = (patch: Partial<Draft>) => setD((old) => ({ ...old, ...patch }));
  const { done, snooze, dismiss } = useReminderActions(bid, zone, onClose);

  // Only what changed is sent; a field left alone is never touched on the server.
  const changes: Record<string, unknown> = {};
  if (d.title.trim() !== first.title) changes.title = d.title.trim();
  if (dueOf(d) !== dueOf(first)) changes.due_at = dueOf(d);
  if (d.allDay !== first.allDay) changes.all_day = d.allDay;
  if (d.kind !== first.kind) changes.kind = d.kind;
  if (d.importance !== first.importance) changes.importance = d.importance;
  if (d.repeat !== first.repeat) changes.repeat = d.repeat;
  if (d.notes !== first.notes) changes.notes = d.notes;
  if ([...d.leads].sort().join() !== [...first.leads].sort().join()) changes.notify_before_minutes = d.leads;
  const changed = Object.keys(changes).length > 0;
  const save = useAction(() => api.patch<Reminder>(bpath(bid, `/reminders/${r.id}`), changes), {
    invalidate: calendarPaths(bid),
    success: "Changes saved",
  });

  const active = r.status === "active";
  const by = addedBy(r);
  const says = repeatSays(r.repeat);
  const choices = laterChoices(zone);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-1.5">
        <Pill word={r.overdue ? { label: "Overdue", tone: "critical" } : reminderStatus(r.status)} />
        <Pill word={{ label: reminderKind(r.kind), tone: "neutral" }} />
        {r.importance === "high" ? <Pill word={{ label: importanceWord(r.importance), tone: "critical" }} /> : null}
        {by ? <Pill word={{ label: by, tone: "neutral" }} /> : null}
      </div>

      {active && canEdit ? (
        <div className="rounded-xl bg-muted p-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="primary" loading={done.isPending} onClick={() => done.mutate(r)}>
              Done
            </Button>
            <Select
              aria-label="Remind me later"
              className="h-9 w-auto min-w-44 text-sm"
              value=""
              disabled={snooze.isPending}
              onChange={(e) => {
                const pick = choices.find((c) => c.key === e.target.value);
                if (pick) snooze.mutate({ id: r.id, minutes: pick.minutes });
              }}
            >
              <option value="">Remind me later</option>
              {choices.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </Select>
            <Button variant="ghost" onClick={() => setAsking(true)}>
              Not needed
            </Button>
          </div>
          {r.repeat !== "none" ? (
            <p className="mt-2 text-[13px] text-muted-foreground">
              Done means done for this time: it then moves to its next date and stays on your list.
            </p>
          ) : null}
          {asking ? (
            <div className="mt-3 border-t border-border pt-3 text-sm">
              <p className="font-medium">Remove this reminder?</p>
              <p className="mt-0.5 text-foreground/80">
                You will not be warned about it, and it cannot be brought back.
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <Button size="sm" variant="danger" loading={dismiss.isPending} onClick={() => dismiss.mutate(r)}>
                  Yes, remove it
                </Button>
                <Button size="sm" onClick={() => setAsking(false)}>
                  Keep it
                </Button>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      <Facts
        rows={[
          ["Due", dueLabel(r, zone)],
          ["Repeats", says],
          ["Next warning", active && r.next_notify_at ? dayTimeLabel(r.next_notify_at, zone) : null],
          ["Last warning sent", r.last_notified_at ? dayTimeLabel(r.last_notified_at, zone) : null],
          ["Warnings", !active || !canEdit ? r.notify_before_minutes.map(leadLabel).join(", ") : null],
          ["Notes", !active || !canEdit ? r.notes : null],
        ]}
      />
      {active && !r.next_notify_at ? (
        <p className="text-[13px] text-muted-foreground">
          No more warnings are planned for this one. It stays on your list until it is done.
        </p>
      ) : null}

      {r.event_id ? (
        <Notice>
          This reminder comes with an event, and its day follows the event.{" "}
          <Button size="sm" variant="plain" onClick={() => onOpenEvent(r.event_id as string)}>
            Open the event
          </Button>
        </Notice>
      ) : null}

      {!active ? (
        <Notice>
          This reminder is finished. A finished reminder cannot be brought back; add a new one if you need it again.
        </Notice>
      ) : canEdit ? (
        <form
          className="space-y-4 border-t border-border pt-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (changed && d.title.trim() && !save.isPending) save.mutate();
          }}
        >
          <p className="text-sm font-semibold">Change it</p>
          <Fields d={d} set={set} fixedDay={!!r.event_id} />
          <div className="flex justify-end">
            <Button type="submit" variant="primary" loading={save.isPending} disabled={!changed || !d.title.trim()}>
              Save changes
            </Button>
          </div>
        </form>
      ) : null}
    </div>
  );
}
