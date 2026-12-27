/** The week as a grid: days across, hours down, drawn with plain boxes. On a phone, one day at a time. */
import { Plus } from "lucide-react";
import { cn } from "@/lib/cn";
import { addDays, dayLabel, dayOf, hourLabel, timeLabel, toMinutes, wall, weekdayOf } from "./time";
import type { CalEvent, EventStart, Hours, Reminder } from "./types";
import { eventKind, inviteWord, WEEKDAY_KEYS, waitsForYes, yoursToTell } from "./words";

const HOUR = 48; // pixels for one hour

interface Piece {
  e: CalEvent;
  /** Minutes since the day began, cut to this day. */
  from: number;
  to: number;
  /** Which of `cols` side-by-side columns it sits in when events overlap. */
  col: number;
  cols: number;
}

/** The part of each event that falls on a day, placed side by side where they overlap. */
export function piecesFor(day: string, events: CalEvent[], zone: string): Piece[] {
  const raw: Piece[] = [];
  for (const e of events) {
    const a = wall(e.starts_at, zone);
    const b = wall(e.ends_at, zone);
    if (a.day > day || b.day < day) continue;
    const from = a.day < day ? 0 : a.minutes;
    const to = b.day > day ? 1440 : b.minutes;
    if (to <= from) continue;
    raw.push({ e, from, to, col: 0, cols: 1 });
  }
  raw.sort((x, y) => x.from - y.from || y.to - x.to);
  // Events that touch form a group; inside it each takes the first column that is free.
  let group: Piece[] = [];
  let groupEnd = -1;
  const close = () => {
    const cols = Math.max(0, ...group.map((p) => p.col)) + 1;
    for (const p of group) p.cols = cols;
    group = [];
  };
  for (const p of raw) {
    if (group.length && p.from >= groupEnd) close();
    const taken = new Set(group.filter((g) => g.to > p.from).map((g) => g.col));
    let col = 0;
    while (taken.has(col)) col += 1;
    p.col = col;
    group.push(p);
    groupEnd = Math.max(groupEnd, p.to);
  }
  if (group.length) close();
  return raw;
}

const windowsOf = (hours: Hours | undefined, day: string): [number, number][] =>
  (hours?.working_hours[WEEKDAY_KEYS[weekdayOf(day)] ?? ""] ?? []).map(([a, b]) => [toMinutes(a), toMinutes(b)]);

export function WeekGrid({
  days,
  events,
  reminders,
  hours,
  zone,
  canEdit,
  onEvent,
  onReminder,
  onNew,
  onDay,
}: {
  days: string[];
  events: CalEvent[];
  reminders: Reminder[];
  hours: Hours | undefined;
  zone: string;
  canEdit: boolean;
  onEvent: (id: string) => void;
  onReminder: (id: string) => void;
  onNew: (start: EventStart) => void;
  /** Open the list on one day (when a day holds more reminders than fit). */
  onDay: (day: string) => void;
}) {
  const now = wall(new Date(), zone);
  const pieces = new Map(days.map((d) => [d, piecesFor(d, events, zone)]));

  // Show the working day, widened to hold whatever is booked outside it.
  let first = 24;
  let last = 0;
  for (const d of days) {
    for (const [a, b] of windowsOf(hours, d)) {
      first = Math.min(first, Math.floor(a / 60));
      last = Math.max(last, Math.ceil(b / 60));
    }
  }
  if (first >= last) {
    first = 8;
    last = 18;
  }
  for (const list of pieces.values()) {
    for (const p of list) {
      first = Math.min(first, Math.floor(p.from / 60));
      last = Math.max(last, Math.ceil(p.to / 60));
    }
  }
  first = Math.max(0, first);
  last = Math.min(24, Math.max(last, first + 1));
  const rows = Array.from({ length: last - first }, (_, i) => first + i);
  const top = (minutes: number) => ((minutes - first * 60) / 60) * HOUR;
  const columns = { gridTemplateColumns: `3.25rem repeat(${days.length}, minmax(0, 1fr))` };

  return (
    <div className="overflow-hidden rounded-xl bg-card shadow-xs ring-1 ring-border">
      {/* the days */}
      <div className="grid border-b border-border" style={columns}>
        <div />
        {days.map((d) => {
          const isToday = d === now.day;
          return (
            <div key={d} className="flex items-center justify-between gap-1 border-s border-border px-2 py-2">
              <p
                className={cn(
                  "min-w-0 truncate text-[13px]",
                  isToday ? "font-semibold text-link" : "text-foreground/80",
                )}
              >
                {dayLabel(d, { weekday: "short", day: "numeric" })}
                {isToday ? <span className="ms-1.5 text-xs font-medium">Today</span> : null}
              </p>
              {canEdit ? (
                <button
                  type="button"
                  aria-label={`Add an event on ${dayLabel(d, { weekday: "long", day: "numeric", month: "long" })}`}
                  onClick={() => onNew({ day: d })}
                  className="shrink-0 rounded-full p-1 text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
                >
                  <Plus className="size-4" aria-hidden />
                </button>
              ) : null}
            </div>
          );
        })}
      </div>

      {/* what is due on each day */}
      {reminders.length ? (
        <div className="grid border-b border-border" style={columns}>
          <div className="px-1.5 py-2 text-end text-xs text-muted-foreground">Due</div>
          {days.map((d) => {
            const due = reminders.filter((r) => dayOf(r.due_at, zone) === d);
            return (
              <div key={d} className="min-w-0 space-y-1 border-s border-border p-1">
                {due.slice(0, 3).map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => onReminder(r.id)}
                    aria-label={r.overdue ? `Overdue reminder: ${r.title}` : `Reminder: ${r.title}`}
                    className={cn(
                      "block w-full truncate rounded-md px-1.5 py-0.5 text-start text-xs font-medium focus-visible:outline-2 focus-visible:outline-ring",
                      r.overdue
                        ? "bg-destructive/10 text-destructive"
                        : "bg-warning/12 text-foreground hover:brightness-95",
                    )}
                  >
                    {r.overdue ? <span className="font-semibold">Late: </span> : null}
                    {r.title}
                  </button>
                ))}
                {due.length > 3 ? (
                  <button
                    type="button"
                    onClick={() => onDay(d)}
                    className="block w-full rounded-md px-1.5 py-0.5 text-start text-xs text-link hover:underline"
                  >
                    {due.length - 3} more
                  </button>
                ) : null}
              </div>
            );
          })}
        </div>
      ) : null}

      {/* the hours */}
      <div className="grid" style={columns}>
        <div className="relative" style={{ height: rows.length * HOUR }}>
          {rows.map((h, i) => (
            <span
              key={h}
              className="absolute end-1.5 text-xs text-muted-foreground tabular"
              style={{ top: i * HOUR + (i === 0 ? 2 : -8) }}
            >
              {hourLabel(h)}
            </span>
          ))}
        </div>
        {days.map((d) => {
          const open = windowsOf(hours, d);
          const list = pieces.get(d) ?? [];
          return (
            <div key={d} className="relative border-s border-border bg-muted" style={{ height: rows.length * HOUR }}>
              {/* open hours are the lighter stretch; outside them the column stays shaded */}
              {open.map(([a, b]) => {
                const from = Math.max(a, first * 60);
                const to = Math.min(b, last * 60);
                return to > from ? (
                  <div
                    key={`${a}-${b}`}
                    className="absolute inset-x-0 bg-card"
                    style={{ top: top(from), height: top(to) - top(from) }}
                  />
                ) : null;
              })}
              {rows.map((h, i) => (
                <button
                  key={h}
                  type="button"
                  tabIndex={-1}
                  disabled={!canEdit}
                  aria-label={`Add an event on ${dayLabel(d)} at ${hourLabel(h)}`}
                  onClick={() => onNew({ day: d, time: `${String(h).padStart(2, "0")}:00` })}
                  className={cn("absolute inset-x-0 border-border enabled:hover:bg-accent", i > 0 && "border-t")}
                  style={{ top: i * HOUR, height: HOUR }}
                />
              ))}
              {d === now.day && now.minutes >= first * 60 && now.minutes <= last * 60 ? (
                <div
                  className="pointer-events-none absolute inset-x-0 z-10 border-t-2 border-destructive"
                  style={{ top: top(now.minutes) }}
                  aria-hidden
                />
              ) : null}
              {list.map((p) => {
                const height = Math.max(top(p.to) - top(p.from) - 2, 20);
                const waiting = waitsForYes(p.e) || yoursToTell(p.e);
                const invite = inviteWord(p.e);
                const says = `${p.e.title}, ${timeLabel(p.e.starts_at, zone)} to ${timeLabel(p.e.ends_at, zone)}`;
                return (
                  <button
                    key={p.e.id}
                    type="button"
                    onClick={() => onEvent(p.e.id)}
                    aria-label={invite ? `${says}. ${invite.label}` : says}
                    className={cn(
                      "absolute z-[5] overflow-hidden rounded-md border-s-[3px] px-1.5 py-0.5 text-start text-xs leading-tight shadow-xs focus-visible:outline-2 focus-visible:outline-ring",
                      waiting
                        ? "border-warning bg-[color-mix(in_oklab,var(--warning-solid)_18%,var(--card))] text-foreground"
                        : p.e.kind === "focus"
                          ? "border-muted-foreground bg-[color-mix(in_oklab,var(--foreground)_7%,var(--card))] text-foreground"
                          : "border-ring bg-[color-mix(in_oklab,var(--ring)_12%,var(--card))] text-foreground",
                    )}
                    style={{
                      top: top(p.from) + 1,
                      height,
                      insetInlineStart: `calc(${(p.col / p.cols) * 100}% + 2px)`,
                      width: `calc(${100 / p.cols}% - 4px)`,
                    }}
                  >
                    <span className="block truncate font-semibold">{p.e.title}</span>
                    {height >= 34 ? (
                      <span className="block truncate text-foreground/80 tabular">
                        {timeLabel(p.e.starts_at, zone)}
                      </span>
                    ) : null}
                    {height >= 50 && waiting ? (
                      <span className="block truncate font-medium text-warning">
                        {yoursToTell(p.e) ? "Yours to invite" : "Waits for your yes"}
                      </span>
                    ) : null}
                    {height >= 50 && !waiting && p.e.kind !== "meeting" ? (
                      <span className="block truncate text-foreground/80">{eventKind(p.e.kind)}</span>
                    ) : null}
                  </button>
                );
              })}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** The seven days of a week as a strip of buttons, for a phone where only one day fits. */
export function DayStrip({
  days,
  picked,
  busy,
  today,
  onPick,
}: {
  days: string[];
  picked: string;
  /** Days that have something on them. */
  busy: Set<string>;
  today: string;
  onPick: (day: string) => void;
}) {
  return (
    <div className="mb-3 grid grid-cols-7 gap-1">
      {days.map((d) => (
        <button
          key={d}
          type="button"
          aria-pressed={d === picked}
          aria-label={
            busy.has(d)
              ? `${dayLabel(d, { weekday: "long", day: "numeric", month: "long" })}, something is on`
              : dayLabel(d, { weekday: "long", day: "numeric", month: "long" })
          }
          onClick={() => onPick(d)}
          className={cn(
            "flex flex-col items-center rounded-xl py-1.5 text-xs",
            d === picked ? "bg-accent font-semibold text-link" : "text-foreground/80 hover:bg-muted",
            d === today && d !== picked && "text-link",
          )}
        >
          <span>{dayLabel(d, { weekday: "narrow" })}</span>
          <span className="text-sm tabular">{dayLabel(d, { day: "numeric" })}</span>
          <span
            className={cn("mt-0.5 size-1.5 rounded-full", busy.has(d) ? "bg-primary" : "bg-transparent")}
            aria-hidden
          />
        </button>
      ))}
    </div>
  );
}

export const weekDays = (start: string): string[] => Array.from({ length: 7 }, (_, i) => addDays(start, i));
