/** Reminders: everything with a date that must not be forgotten, most urgent first. */
import { Bell, ClipboardPaste, Plus } from "lucide-react";
import { useState } from "react";
import { Section, Stat, Stats, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Segmented, Select, Switch } from "@/components/ui";
import { cn } from "@/lib/cn";
import { bpath, useList } from "@/lib/queries";
import { PasteSheet } from "./capture";
import { ListsLoaded, More, Pill } from "./parts";
import { laterChoices, useReminderActions } from "./reminder-actions";
import { dueLabel } from "./reminder-form";
import { addDays, dayOf, dayTimeLabel, today } from "./time";
import type { Reminder } from "./types";
import {
  addedBy,
  importanceWord,
  REMINDER_KINDS,
  reminderKind,
  reminderKinds,
  reminderStatus,
  repeatSays,
} from "./words";

type Bucket = "overdue" | "today" | "week" | "later";
const BUCKETS: { key: Bucket; title: string }[] = [
  { key: "overdue", title: "Overdue" },
  { key: "today", title: "Today" },
  { key: "week", title: "In the next 7 days" },
  { key: "later", title: "Later" },
];

/** Something for a whole day is "today" all day long, not late from the morning on. */
export function bucketOf(r: Reminder, zone: string): Bucket {
  const day = dayOf(r.due_at, zone);
  const now = today(zone);
  if (day < now) return "overdue";
  if (day === now) return r.overdue && !r.all_day ? "overdue" : "today";
  return day <= addDays(now, 7) ? "week" : "later";
}

/** What the tab's little number counts: late, or due today. */
export const needsYou = (rows: Reminder[], zone: string): number =>
  rows.filter((r) => ["overdue", "today"].includes(bucketOf(r, zone))).length;

/** The reminders people and the AI team added; the ones that only repeat the calendar's events are left out. */
export const ownReminders = (bid: string): string => bpath(bid, "/reminders?status=active&source=person,agent");

export function RemindersTab({
  bid,
  zone,
  canEdit,
  onOpen,
  onNew,
}: {
  bid: string;
  zone: string;
  canEdit: boolean;
  onOpen: (id: string) => void;
  onNew: () => void;
}) {
  const [showParam, setShow] = useParam("show");
  const finished = showParam === "finished";
  const [kind, setKind] = useParam("kind");
  const [withEvents, setWithEvents] = useState(false);
  const [pasting, setPasting] = useState(false);

  const all = useList<Reminder>(ownReminders(bid));
  const path =
    `/reminders?status=${finished ? "done,dismissed" : "active"}` +
    (withEvents ? "" : "&source=person,agent") +
    (kind ? `&kind=${encodeURIComponent(kind)}` : "");
  const list = useList<Reminder>(bpath(bid, path));
  const actions = useReminderActions(bid, zone);
  const choices = laterChoices(zone);

  const counts = { overdue: 0, today: 0, week: 0, later: 0 };
  for (const r of all.rows ?? []) counts[bucketOf(r, zone)] += 1;
  const kinds = [...new Set([...REMINDER_KINDS, ...(kind ? [kind] : [])])];

  const row = (r: Reminder, late: boolean) => {
    const by = addedBy(r);
    const says = repeatSays(r.repeat);
    return (
      <li key={r.id} className="flex items-start gap-2 px-5 py-3">
        <button
          type="button"
          onClick={() => onOpen(r.id)}
          className="-mx-2 min-w-0 flex-1 rounded-[10px] px-2 py-0.5 text-start hover:bg-fill-2 focus-visible:bg-fill-2 focus-visible:outline-none"
        >
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="text-[15px] font-medium">{r.title}</span>
            {r.importance === "high" ? <Badge tone="critical">{importanceWord(r.importance)}</Badge> : null}
            {finished ? <Pill word={reminderStatus(r.status)} /> : null}
          </span>
          <span className="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[13px] text-text-2">
            <span className={cn(late && "font-medium text-critical")}>{dueLabel(r, zone)}</span>
            <span>{reminderKind(r.kind)}</span>
            {says ? <span>{says}</span> : null}
            {by ? <span>{by}</span> : null}
          </span>
          {!finished && r.next_notify_at ? (
            <span className="mt-0.5 block text-[12.5px] text-muted">
              Next warning: {dayTimeLabel(r.next_notify_at, zone)}
            </span>
          ) : null}
        </button>
        {!finished && canEdit ? (
          <div className="flex shrink-0 items-center gap-1.5">
            <Select
              aria-label={`Remind me later about ${r.title}`}
              className="hidden h-8 w-28 px-2 text-[13px] md:block"
              value=""
              onChange={(e) => {
                const pick = choices.find((c) => c.key === e.target.value);
                if (pick) actions.snooze.mutate({ id: r.id, minutes: pick.minutes });
              }}
            >
              <option value="">Later</option>
              {choices.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </Select>
            <Button
              size="sm"
              aria-label={`Done: ${r.title}`}
              loading={actions.done.isPending && actions.done.variables?.id === r.id}
              onClick={() => actions.done.mutate(r)}
            >
              Done
            </Button>
          </div>
        ) : null}
      </li>
    );
  };

  return (
    <>
      <Stats className="grid-cols-3 lg:grid-cols-3">
        <Stat
          label="Overdue"
          value={all.rows ? counts.overdue : "—"}
          tone={counts.overdue > 0 ? "critical" : undefined}
          hint={counts.overdue > 0 ? "Past the day they were due" : "Nothing is late"}
        />
        <Stat label="Due today" value={all.rows ? counts.today : "—"} />
        <Stat label="In the next 7 days" value={all.rows ? counts.week : "—"} />
      </Stats>
      <Section
        title="Reminders"
        subtitle="Renewals, deadlines, payments and things to do. Your AI team adds what it learns from contracts, tax dates and new hires."
        action={
          canEdit ? (
            <div className="flex flex-wrap gap-2">
              <Button icon={<ClipboardPaste className="size-4" aria-hidden />} onClick={() => setPasting(true)}>
                Paste a letter
              </Button>
              <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={onNew}>
                New reminder
              </Button>
            </div>
          ) : null
        }
        flush
      >
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 pb-3">
          <Segmented
            value={finished ? "finished" : "todo"}
            onChange={(v) => setShow(v === "finished" ? "finished" : null)}
            options={[
              { value: "todo", label: "To do" },
              { value: "finished", label: "Finished" },
            ]}
          />
          <span className="flex items-center gap-2 text-[13px] text-text-2">
            <span aria-hidden>Kind</span>
            <Select
              aria-label="Kind"
              className="h-8 w-auto min-w-32 px-2 text-[13px]"
              value={kind ?? ""}
              onChange={(e) => setKind(e.target.value || null)}
            >
              <option value="">All</option>
              {kinds.map((k) => (
                <option key={k} value={k}>
                  {reminderKinds(k)}
                </option>
              ))}
            </Select>
          </span>
          <span className="flex items-center gap-2 text-[13px] text-text-2">
            <Switch
              label="Also show the reminders that come with my events"
              checked={withEvents}
              onCheckedChange={setWithEvents}
            />
            <span>Also show the ones that come with my events</span>
          </span>
        </div>
        <ListsLoaded lists={[list]}>
          {() => {
            const rows = list.rows ?? [];
            if (!rows.length)
              return (
                <EmptyState
                  icon={<Bell className="size-5" aria-hidden />}
                  title={
                    finished
                      ? "Nothing finished yet"
                      : kind || withEvents
                        ? "Nothing of this kind to do"
                        : "Nothing to remember right now"
                  }
                  body={
                    finished
                      ? "Reminders you mark as done or not needed are kept here."
                      : "Add a reminder, or paste a letter and we will find the dates."
                  }
                  action={
                    !finished && canEdit ? (
                      <Button variant="primary" onClick={onNew}>
                        New reminder
                      </Button>
                    ) : null
                  }
                />
              );
            if (finished)
              return (
                <ul className="divide-y divide-hairline border-t border-hairline" aria-label="Finished reminders">
                  {[...rows].reverse().map((r) => row(r, false))}
                </ul>
              );
            return BUCKETS.map((b) => {
              const mine = rows.filter((r) => bucketOf(r, zone) === b.key);
              if (!mine.length) return null;
              return (
                <div key={b.key} className="border-t border-hairline">
                  <h3
                    className={cn(
                      "px-5 pt-3 pb-1 text-[12.5px] font-semibold tracking-wide uppercase",
                      b.key === "overdue" ? "text-critical" : "text-muted",
                    )}
                  >
                    {b.title}
                  </h3>
                  <ul className="divide-y divide-hairline" aria-label={b.title}>
                    {mine.map((r) => row(r, b.key === "overdue"))}
                  </ul>
                </div>
              );
            });
          }}
        </ListsLoaded>
        <More list={list} />
      </Section>
      <PasteSheet bid={bid} zone={zone} open={pasting} onClose={() => setPasting(false)} />
    </>
  );
}
