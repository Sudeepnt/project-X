/** Plain words for what the server sends. Anything new the server starts sending still reads as words. */
import { formatNumber, sentence } from "@/lib/format";
import type { CalEvent, Reminder } from "./types";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}

/* ------------------------------------------------------------------ events */

const EVENT_KIND: Record<string, string> = {
  meeting: "Meeting",
  focus: "Time for own work",
  other: "Other",
};
export const eventKind = (kind: string): string => EVENT_KIND[kind] ?? sentence(kind);
export const EVENT_KINDS = Object.keys(EVENT_KIND);

/** The people at an event: names, or the address when there is no name. */
export const personName = (p: { name: string | null; email: string }): string => p.name || p.email;

export function peopleLine(e: CalEvent): string | null {
  const names = e.attendees.map(personName);
  if (!names.length) return null;
  if (names.length <= 3) return names.join(", ");
  return `${names.slice(0, 2).join(", ")} and ${formatNumber(names.length - 2)} more`;
}

/** Where the invitation stands. Null when nobody is invited. Never "sent" while a yes is still owed. */
export function inviteWord(e: CalEvent): Word | null {
  const state = e.invite_state ?? (e.invite_decision_id ? "waiting" : null);
  if (state === "sending") return { label: "Being sent now", tone: "accent" };
  if (e.status === "cancelled") {
    if (state === "waiting") return { label: "Telling people waits for your yes", tone: "warning" };
    if (state === "yours") return { label: "Yours to tell the people invited", tone: "warning" };
    return null;
  }
  if (!e.attendees.length) return null;
  if (state === "yours") {
    return e.invited
      ? { label: "Yours to send the new time", tone: "warning" }
      : { label: "Yours to invite them", tone: "warning" };
  }
  if (state === "waiting") {
    return e.invited
      ? { label: "New time waiting for your yes", tone: "warning" }
      : { label: "Invitation waiting for your yes", tone: "warning" };
  }
  if (state === "failed") return { label: "The invitation could not be sent", tone: "critical" };
  if (state) return { label: sentence(state), tone: "neutral" };
  if (!e.invited) return { label: "Nobody emailed yet", tone: "neutral" };
  if (!e.invite_up_to_date) return { label: "New time not sent", tone: "neutral" };
  return { label: "Invited", tone: "good" };
}
/** True while a yes is owed before anyone is emailed. */
export const waitsForYes = (e: CalEvent): boolean =>
  !!e.invite_decision_id && (e.invite_state ?? "waiting") === "waiting";
/** True when the founder keeps invitations to themselves: nobody is emailed, telling people is a task of theirs. */
export const yoursToTell = (e: CalEvent): boolean => !!e.invite_decision_id && e.invite_state === "yours";

const EVENT_STATUS: Record<string, Word> = {
  scheduled: { label: "Booked", tone: "accent" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};
export const eventStatus = (status: string): Word =>
  EVENT_STATUS[status] ?? { label: sentence(status), tone: "neutral" };

export const bookedBy = (source: string): string | null => {
  if (source === "agent") return "Booked by your AI team";
  if (source === "person") return null;
  return sentence(source);
};

/* ------------------------------------------------------------------ reminders */

const REMINDER_KIND: Record<string, { one: string; many: string }> = {
  renewal: { one: "Renewal", many: "Renewals" },
  deadline: { one: "Deadline", many: "Deadlines" },
  payment: { one: "Payment", many: "Payments" },
  follow_up: { one: "Follow-up", many: "Follow-ups" },
  task: { one: "Task", many: "Tasks" },
  meeting: { one: "Meeting", many: "Meetings" },
  other: { one: "Other", many: "Other" },
};
export const REMINDER_KINDS = Object.keys(REMINDER_KIND);
export const reminderKind = (kind: string): string => REMINDER_KIND[kind]?.one ?? sentence(kind);
export const reminderKinds = (kind: string): string => REMINDER_KIND[kind]?.many ?? sentence(kind);

const REMINDER_STATUS: Record<string, Word> = {
  active: { label: "To do", tone: "accent" },
  done: { label: "Done", tone: "good" },
  dismissed: { label: "Not needed", tone: "neutral" },
};
export const reminderStatus = (status: string): Word =>
  REMINDER_STATUS[status] ?? { label: sentence(status), tone: "neutral" };

const IMPORTANCE: Record<string, string> = { low: "Can wait", normal: "Normal", high: "Important" };
export const importanceWord = (importance: string): string => IMPORTANCE[importance] ?? sentence(importance);
export const IMPORTANCES = Object.keys(IMPORTANCE);

const REPEAT: Record<string, { pick: string; says: string | null }> = {
  none: { pick: "Never", says: null },
  daily: { pick: "Every day", says: "Repeats every day" },
  weekly: { pick: "Every week", says: "Repeats every week" },
  monthly: { pick: "Every month", says: "Repeats every month" },
  yearly: { pick: "Every year", says: "Repeats every year" },
};
export const REPEATS = Object.keys(REPEAT);
export const repeatPick = (repeat: string): string => REPEAT[repeat]?.pick ?? sentence(repeat);
export const repeatSays = (repeat: string): string | null =>
  repeat in REPEAT ? (REPEAT[repeat]?.says ?? null) : `Repeats: ${sentence(repeat).toLowerCase()}`;

export const addedBy = (r: Reminder): string | null => {
  if (r.source === "agent") return "Added by your AI team";
  if (r.source === "calendar") return "Comes with an event";
  if (r.source === "person") return null;
  return sentence(r.source);
};

/** How long before it is due a warning comes. The choices a form offers, then anything else in words. */
export const LEADS: { minutes: number; label: string }[] = [
  { minutes: 0, label: "At the time" },
  { minutes: 15, label: "15 minutes before" },
  { minutes: 60, label: "1 hour before" },
  { minutes: 1440, label: "1 day before" },
  { minutes: 4320, label: "3 days before" },
  { minutes: 10080, label: "1 week before" },
  { minutes: 20160, label: "2 weeks before" },
  { minutes: 43200, label: "30 days before" },
];
export function leadLabel(minutes: number): string {
  const known = LEADS.find((l) => l.minutes === minutes);
  if (known) return known.label;
  if (minutes % 1440 === 0) return `${formatNumber(minutes / 1440)} days before`;
  if (minutes % 60 === 0) return `${formatNumber(minutes / 60)} hours before`;
  return `${formatNumber(minutes)} minutes before`;
}

/** A length of time in the words people use. */
export function lengthLabel(minutes: number): string {
  if (minutes === 60) return "1 hour";
  if (minutes < 60) return `${formatNumber(minutes)} minutes`;
  if (minutes % 1440 === 0) return minutes === 1440 ? "1 day" : `${formatNumber(minutes / 1440)} days`;
  if (minutes % 60 === 0) return `${formatNumber(minutes / 60)} hours`;
  if (minutes < 1440) return `${formatNumber(Math.floor(minutes / 60))} h ${formatNumber(minutes % 60)} min`;
  return `${formatNumber(Math.round(minutes / 60))} hours`;
}

/** Why something found in pasted text was left out. The server's own words when they are new. */
const SKIPPED: Record<string, string> = {
  "Already in the past": "Its date has already passed",
  "Already stored": "You already have this reminder",
  "The date isn't in the text": "We could not find its date in the text",
  "Too far in the future": "Its date is too far away",
  "No date": "It has no date",
};
export const skippedWhy = (reason: string): string =>
  SKIPPED[reason] ?? (reason.startsWith("Not a") ? "Its date could not be read" : reason);

/* ------------------------------------------------------------------ connected calendars */

/** The calendars a business can connect, by the key the server uses. A new one only needs a line here. */
export const PROVIDERS: { key: string; label: string }[] = [
  { key: "google", label: "Google Calendar" },
  { key: "microsoft", label: "Outlook" },
];
export const providerLabel = (key: string): string => PROVIDERS.find((p) => p.key === key)?.label ?? sentence(key);

/** What to say when someone comes back from signing in at the calendar's own site. */
export const CONNECT_PROBLEM: Record<string, string> = {
  denied: "You did not allow access, so nothing was connected.",
  expired: "That took too long. Please try again.",
};
export const connectProblem = (code: string): string =>
  CONNECT_PROBLEM[code] ?? "The calendar could not be connected. Please try again.";

/** The server's keys for the days of the week, Monday first. */
export const WEEK_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
/** The server's key for a weekday number (0 is Sunday). */
export const WEEKDAY_KEYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
