/** Pieces the tabs of this hub share. */
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Badge, Button, Skeleton } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Link } from "@/lib/nav";
import { bpath, useApi, useMe } from "@/lib/queries";
import { addDays, dayName, dayOf, safeZone, timeLabel } from "./time";
import type { CalEvent, FreeTime, Slot } from "./types";
import type { Word } from "./words";

/* ------------------------------------------------------------------ where things are */

export const hubPath = (bid: string) => `/b/${bid}/calendar`;
export const decisionPath = (bid: string, id: string) => `/b/${bid}/decisions/${id}`;
/** Everything this area reads, so one write refreshes all of it; and the cards, which change with it. */
export const calendarPaths = (bid: string): string[] => [
  bpath(bid, "/calendar"),
  bpath(bid, "/reminders"),
  bpath(bid, "/decisions"),
];

/** A link to a page of the app, with what goes after the question mark kept apart. */
export function Go({
  to,
  search,
  className,
  children,
}: {
  to: string;
  search?: Record<string, string>;
  className?: string;
  children: ReactNode;
}) {
  return (
    <Link
      to={to as string}
      search={(search ?? {}) as never}
      className={className ?? "font-medium text-accent underline-offset-4 hover:underline"}
    >
      {children}
    </Link>
  );
}

/* ------------------------------------------------------------------ whose clock, and who may change things */

interface Place {
  /** The business's own time zone, as the server gives it. Undefined until it is known. */
  zone: string | undefined;
  /** The server decides in the end; this only keeps buttons a viewer cannot use off the screen. */
  canEdit: boolean;
  isOwner: boolean;
}

export function usePlace(bid: string): Place {
  const me = useMe();
  const mine = me.data?.businesses.find((b) => b.id === bid);
  // Someone who is not listed as a member still gets the zone from the calendar itself.
  const asked = useApi<{ timezone: string }>(bpath(bid, "/calendar/events?limit=1"), {
    enabled: !!me.data && !mine?.timezone,
  });
  const zone = mine?.timezone ?? asked.data?.timezone;
  return {
    zone: zone ? safeZone(zone) : me.data && asked.error ? "UTC" : undefined,
    canEdit: mine?.role !== "viewer",
    isOwner: !mine?.role || mine.role === "owner",
  };
}

/* ------------------------------------------------------------------ small pieces */

export function Pill({ word, className }: { word: Word; className?: string }) {
  return (
    <Badge tone={word.tone} className={cn("tracking-normal", className)}>
      {word.label}
    </Badge>
  );
}

/** A calm line: something to know, with one way forward. */
export function Notice({
  tone = "neutral",
  children,
  className,
}: {
  tone?: "neutral" | "warning" | "critical" | "good";
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-[14px] px-4 py-3 text-[14px]",
        tone === "neutral" && "bg-fill-2 text-text-2",
        tone === "warning" && "bg-[var(--warning-soft)] text-text",
        tone === "critical" && "bg-[var(--critical-soft)] text-critical",
        tone === "good" && "bg-[var(--good-soft)] text-text",
        className,
      )}
    >
      {children}
    </div>
  );
}

interface ListLike<T> {
  rows: T[] | undefined;
  error: unknown;
  refetch: () => unknown;
}

/** Loading rows, then "try again", then the rows: for lists read with useList. */
export function ListsLoaded({
  lists,
  rows = 3,
  children,
}: {
  lists: ListLike<unknown>[];
  rows?: number;
  children: () => ReactNode;
}) {
  const failed = lists.find((l) => l.error);
  if (failed)
    return (
      <div className="m-5 rounded-[14px] bg-[var(--critical-soft)] px-4 py-3 text-[14px] text-critical">
        {errorMessage(failed.error)}{" "}
        <button
          type="button"
          className="font-medium underline"
          onClick={() => {
            for (const l of lists) l.refetch();
          }}
        >
          Try again
        </button>
      </div>
    );
  if (lists.some((l) => l.rows === undefined))
    return (
      <div className="space-y-2 p-5" aria-busy>
        {Array.from({ length: rows }, (_, i) => i).map((i) => (
          <Skeleton key={i} className="h-12" />
        ))}
      </div>
    );
  return <>{children()}</>;
}

/** "Show more" under a list read with useList. */
export function More({ list }: { list: { hasMore: boolean; more: () => unknown; loadingMore: boolean } }) {
  if (!list.hasMore) return null;
  return (
    <div className="border-t border-hairline px-5 py-3 text-center">
      <Button variant="ghost" size="sm" loading={list.loadingMore} onClick={() => list.more()}>
        Show more
      </Button>
    </div>
  );
}

/**
 * A yes on a card is carried out in the background a moment later (the email goes, the calendar is read).
 * Read again a little later so the screen catches up by itself.
 */
export function useLater(fn: () => unknown) {
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  return () => {
    for (const ms of [1500, 4000, 9000]) timers.current.push(setTimeout(() => latest.current(), ms));
  };
}

/** True on a phone-sized screen, and follows the window. */
export function useNarrow(): boolean {
  const query = "(max-width: 639px)";
  const [narrow, setNarrow] = useState(() => typeof window !== "undefined" && window.matchMedia(query).matches);
  useEffect(() => {
    const m = window.matchMedia(query);
    const on = () => setNarrow(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return narrow;
}

/** When an event is, in one line: "Mon 28 Dec, 10:00 to 10:45". */
export function whenLine(e: Pick<CalEvent, "starts_at" | "ends_at">, zone: string): string {
  const from = dayOf(e.starts_at, zone);
  const to = dayOf(e.ends_at, zone);
  const start = `${dayName(from, zone)}, ${timeLabel(e.starts_at, zone)}`;
  if (from === to) return `${start} to ${timeLabel(e.ends_at, zone)}`;
  return `${start} to ${dayName(to, zone)}, ${timeLabel(e.ends_at, zone)}`;
}

/* ------------------------------------------------------------------ free times to pick from */

/** Open times of a given length, a few per day, as buttons. Used wherever a time is being chosen. */
export function FreeTimes({
  bid,
  zone,
  minutes,
  from,
  onPick,
}: {
  bid: string;
  zone: string;
  minutes: number;
  /** The first day to look at ("2026-12-28"); today when left out. */
  from?: string;
  onPick: (slot: Slot) => void;
}) {
  const length = Math.min(Math.max(minutes, 5), 480);
  const window = from ? `&start=${from}T00:00:00&end=${addDays(from, 14)}T00:00:00` : "";
  const free = useApi<FreeTime>(bpath(bid, `/calendar/free?duration_minutes=${length}&per_day=3&limit=12${window}`));
  if (free.error) return <Notice tone="critical">{errorMessage(free.error)}</Notice>;
  if (!free.data) return <Skeleton className="h-16" />;
  if (!free.data.slots.length)
    return <Notice>No free time in the next two weeks. Try a later day, or change your working hours.</Notice>;
  return <SlotButtons slots={free.data.slots} zone={zone} onPick={onPick} />;
}

/** Slots grouped by day, each a button showing its start. */
export function SlotButtons({
  slots,
  zone,
  onPick,
  showEnd,
}: {
  slots: Slot[];
  zone: string;
  onPick: (slot: Slot) => void;
  showEnd?: boolean;
}) {
  const days = new Map<string, Slot[]>();
  for (const s of slots) {
    const day = dayOf(s.starts_at, zone);
    days.set(day, [...(days.get(day) ?? []), s]);
  }
  return (
    <ul className="space-y-2.5">
      {[...days.entries()].map(([day, list]) => (
        <li key={day} className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <span className="w-24 shrink-0 text-[13px] font-medium text-text-2">{dayName(day, zone)}</span>
          <span className="flex min-w-0 flex-1 flex-wrap gap-1.5">
            {list.map((s) => (
              <button
                key={s.starts_at}
                type="button"
                onClick={() => onPick(s)}
                className="rounded-full bg-accent-soft px-3 py-1 text-[13px] font-medium text-accent tabular hover:brightness-95 focus-visible:outline-2 focus-visible:outline-accent"
              >
                {showEnd
                  ? `${timeLabel(s.starts_at, zone)} to ${timeLabel(s.ends_at, zone)}`
                  : timeLabel(s.starts_at, zone)}
              </button>
            ))}
          </span>
        </li>
      ))}
    </ul>
  );
}

/* ------------------------------------------------------------------ choices as chips */

/** A row of choices where several can be on at once. Each is a button that says whether it is on. */
export function Chips<T extends string | number>({
  options,
  value,
  onChange,
  max,
  label,
}: {
  options: { value: T; label: string }[];
  value: T[];
  onChange: (next: T[]) => void;
  max?: number;
  label: string;
}) {
  return (
    <fieldset className="flex flex-wrap gap-1.5">
      <legend className="sr-only">{label}</legend>
      {options.map((o) => {
        const on = value.includes(o.value);
        const full = !on && max !== undefined && value.length >= max;
        return (
          <button
            key={String(o.value)}
            type="button"
            aria-pressed={on}
            disabled={full}
            onClick={() => onChange(on ? value.filter((v) => v !== o.value) : [...value, o.value])}
            className={cn(
              "rounded-full px-3 py-1.5 text-[13px] font-medium transition-colors disabled:opacity-45",
              on ? "bg-accent-soft text-accent ring-1 ring-accent" : "bg-fill-2 text-text-2 hover:bg-fill",
            )}
          >
            {o.label}
          </button>
        );
      })}
    </fieldset>
  );
}
