/**
 * Days and times on the business's own clock. The server says which time zone that is; every moment it sends is
 * turned into that zone's day ("2026-12-28") and minutes past midnight here, and everything a person reads goes
 * through `formatDate` with that zone. Times are sent back as wall-clock text with no offset, which the server
 * reads in the business's zone, so no screen ever does time zone arithmetic of its own.
 */
import { formatDate } from "@/lib/format";

const makers = new Map<string, Intl.DateTimeFormat>();
function maker(zone: string): Intl.DateTimeFormat {
  let f = makers.get(zone);
  if (!f) {
    const options: Intl.DateTimeFormatOptions = {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    };
    try {
      f = new Intl.DateTimeFormat("en-u-ca-gregory-nu-latn", { ...options, timeZone: zone });
    } catch {
      // A zone this browser doesn't know: fall back to UTC rather than break the page.
      f = new Intl.DateTimeFormat("en-u-ca-gregory-nu-latn", { ...options, timeZone: "UTC" });
    }
    makers.set(zone, f);
  }
  return f;
}

/** A zone this browser can use; anything else reads as UTC. */
export function safeZone(zone: string | undefined | null): string {
  if (!zone) return "UTC";
  return maker(zone).resolvedOptions().timeZone === "UTC" && zone !== "UTC" ? "UTC" : zone;
}

export interface Wall {
  /** "2026-12-28" */
  day: string;
  /** "14:30" */
  time: string;
  /** Minutes since that day began. */
  minutes: number;
}

/** A moment as the wall clock of a zone shows it. */
export function wall(moment: string | Date, zone: string): Wall {
  const parts: Record<string, string> = {};
  for (const p of maker(zone).formatToParts(typeof moment === "string" ? new Date(moment) : moment)) {
    parts[p.type] = p.value;
  }
  const hour = Number(parts.hour) % 24;
  const minute = Number(parts.minute);
  return {
    day: `${parts.year}-${parts.month}-${parts.day}`,
    time: `${String(hour).padStart(2, "0")}:${parts.minute}`,
    minutes: hour * 60 + minute,
  };
}

export const dayOf = (moment: string | Date, zone: string): string => wall(moment, zone).day;
export const today = (zone: string): string => dayOf(new Date(), zone);

const DAY = /^\d{4}-\d{2}-\d{2}$/;
export const isDay = (text: string | undefined | null): text is string =>
  !!text && DAY.test(text) && !Number.isNaN(Date.parse(`${text}T00:00:00Z`));

/** Day arithmetic happens on the calendar alone (UTC midnight), so no zone can shift it. */
const stamp = (day: string): number => Date.parse(`${day}T00:00:00Z`);
export const addDays = (day: string, n: number): string =>
  new Date(stamp(day) + n * 86_400_000).toISOString().slice(0, 10);
export const daysBetween = (from: string, to: string): number => Math.round((stamp(to) - stamp(from)) / 86_400_000);
/** 0 is Sunday. */
export const weekdayOf = (day: string): number => new Date(stamp(day)).getUTCDay();

/** The first day of the week where this person lives (Monday when the browser can't say). */
export function firstWeekday(): number {
  try {
    const locale = new Intl.Locale(navigator.language) as Intl.Locale & {
      getWeekInfo?: () => { firstDay?: number };
      weekInfo?: { firstDay?: number };
    };
    const first = locale.getWeekInfo?.().firstDay ?? locale.weekInfo?.firstDay;
    return typeof first === "number" ? first % 7 : 1;
  } catch {
    return 1;
  }
}
export const weekStart = (day: string, first = firstWeekday()): string =>
  addDays(day, -((weekdayOf(day) - first + 7) % 7));

/** A wall-clock time for the server: no offset, so it is read in the business's own zone. */
export const localStamp = (day: string, time: string): string => `${day}T${time}:00`;

/* ------------------------------------------------------------------ what a person reads */

/** A calendar day, written out ("Mon 28 Dec"). The day is its own, whatever zone the reader is in. */
export const dayLabel = (
  day: string,
  opts: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short" },
): string => formatDate(`${day}T12:00:00Z`, { ...opts, timeZone: "UTC" });

/** "Today", "Tomorrow", "Yesterday", or the day written out. */
export function dayName(day: string, zone: string, opts?: Intl.DateTimeFormatOptions): string {
  const away = daysBetween(today(zone), day);
  if (away === 0) return "Today";
  if (away === 1) return "Tomorrow";
  if (away === -1) return "Yesterday";
  return dayLabel(day, opts);
}

export const timeLabel = (moment: string, zone: string): string =>
  formatDate(moment, { timeZone: zone, hour: "numeric", minute: "2-digit" });

/** An hour of the day as this reader's language writes it ("9 AM", "09"). */
export const hourLabel = (hour: number): string =>
  formatDate(`2000-01-01T${String(hour % 24).padStart(2, "0")}:00:00Z`, { timeZone: "UTC", hour: "numeric" });

/** A time typed as "14:30", written the reader's way. */
export const clockLabel = (time: string): string =>
  formatDate(`2000-01-01T${time}:00Z`, { timeZone: "UTC", hour: "numeric", minute: "2-digit" });

export const dayTimeLabel = (moment: string, zone: string): string =>
  formatDate(moment, {
    timeZone: zone,
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });

export const fullDay = (moment: string, zone: string): string =>
  formatDate(moment, { timeZone: zone, weekday: "long", day: "numeric", month: "long", year: "numeric" });

/** True when this device's clock is in another zone than the business's, so the screen should say whose time it shows. */
export function otherZone(zone: string): boolean {
  const now = new Date();
  const here = new Intl.DateTimeFormat("en-u-ca-gregory-nu-latn", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  })
    .formatToParts(now)
    .map((p) => p.value)
    .join("");
  return (
    here !==
    maker(zone)
      .formatToParts(now)
      .map((p) => p.value)
      .join("")
  );
}

/** The zone's name the way people say it: "Asia/Kolkata" reads "Kolkata". */
export const zoneName = (zone: string): string => (zone.split("/").pop() ?? zone).replace(/_/g, " ");

/* ------------------------------------------------------------------ from now until a wall-clock time */

const wallMinutes = (w: Wall): number => stamp(w.day) / 60_000 + w.minutes;

/** Whole minutes from now until `time` on `day` in the zone (checked against the zone's own clock, so a clock change is counted). */
export function minutesUntil(day: string, time: string, zone: string): number {
  const [h, m] = time.split(":").map(Number);
  const target = stamp(day) / 60_000 + (h ?? 0) * 60 + (m ?? 0);
  const now = new Date();
  let minutes = target - wallMinutes(wall(now, zone));
  const landed = wallMinutes(wall(new Date(now.getTime() + minutes * 60_000), zone));
  minutes += target - landed;
  return Math.round(minutes);
}

/** Minutes between two moments. */
export const minutesBetween = (from: string, to: string): number =>
  Math.round((new Date(to).getTime() - new Date(from).getTime()) / 60_000);

/** "09:30" some minutes later, staying inside the day. */
export function addMinutes(time: string, minutes: number): string {
  const [h, m] = time.split(":").map(Number);
  const total = Math.min(Math.max((h ?? 0) * 60 + (m ?? 0) + minutes, 0), 23 * 60 + 59);
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}
export const toMinutes = (time: string): number => {
  const [h, m] = time.split(":").map(Number);
  return (h ?? 0) * 60 + (m ?? 0);
};
