/** Plain words for what the server sends. Anything new the server starts sending still reads as words. */
import { formatDay, formatMoney, sentence } from "@/lib/format";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}
type Words = Record<string, Word>;
const word =
  (map: Words) =>
  (key: string | null | undefined): Word =>
    map[key ?? ""] ?? { label: key ? sentence(key) : "Not known", tone: "neutral" };
const text = (map: Record<string, string>) => (key: string | null | undefined) =>
  key ? (map[key] ?? sentence(key)) : "";

export const personWord = word({
  onboarding: { label: "Starting soon", tone: "accent" },
  active: { label: "Here", tone: "good" },
  leaving: { label: "Leaving", tone: "warning" },
  left: { label: "Left", tone: "neutral" },
});
export const leaveWord = word({
  pending: { label: "Waiting for a yes", tone: "warning" },
  approved: { label: "Approved", tone: "good" },
  cancelled: { label: "Cancelled", tone: "neutral" },
  declined: { label: "Turned down", tone: "critical" },
});
export const LEAVE_KINDS = ["annual", "sick", "unpaid", "other"] as const;
export const leaveKind = text({ annual: "Paid leave", sick: "Sick", unpaid: "Unpaid", other: "Other" });

export const runWord = word({
  draft: { label: "Waiting for your yes", tone: "warning" },
  approved: { label: "Approved, payment next", tone: "accent" },
  paid: { label: "Paid", tone: "good" },
});
export const claimWord = word({
  submitted: { label: "Waiting", tone: "warning" },
  approved: { label: "Approved, to pay back", tone: "accent" },
  paid: { label: "Paid", tone: "good" },
  rejected: { label: "Turned down", tone: "critical" },
});
export const CLAIM_KINDS = ["travel", "software", "cost", "other"] as const;
export const claimKind = text({ cost: "Cost of work", software: "Software", travel: "Travel", other: "Other" });

export const freelancerWord = word({
  active: { label: "Working with you", tone: "good" },
  ended: { label: "Ended", tone: "neutral" },
});
export const billWord = word({
  open: { label: "To pay", tone: "warning" },
  approved: { label: "Being paid", tone: "accent" },
  paid: { label: "Paid", tone: "good" },
  void: { label: "Cancelled", tone: "neutral" },
});
export const reviewWord = word({
  open: { label: "To do", tone: "warning" },
  done: { label: "Done", tone: "good" },
});
export const openingWord = word({
  open: { label: "Open", tone: "good" },
  paused: { label: "Paused", tone: "warning" },
  filled: { label: "Filled", tone: "accent" },
  closed: { label: "Closed", tone: "neutral" },
});
export const checklistKind = text({ onboarding: "Joining", offboarding: "Leaving" });
export const stepsTitle = text({ onboarding: "Joining steps", offboarding: "Leaving steps" });
export const stepOwner = text({ founder: "You", manager: "Their manager", employee: "The person" });

/** The steps a candidate goes through, in order, and the two ways out. */
export const STAGES = ["applied", "screen", "interview", "offer", "hired"] as const;
export const OUT = ["rejected", "withdrawn"];
export const stageWord = text({
  applied: "Applied",
  screen: "First look",
  interview: "Interview",
  offer: "Offer made",
  hired: "Hired",
  rejected: "We said no",
  withdrawn: "They pulled out",
});

/** "probation" or "2026-H2" as a person would say it. */
export function cycleName(cycle: string): string {
  if (cycle === "probation") return "Probation review";
  const half = cycle.match(/^(\d{4})-H([12])$/);
  if (half) return half[2] === "1" ? `First half of ${half[1]}` : `Second half of ${half[1]}`;
  return sentence(cycle);
}

/** A team's name as the server keeps it (lower case) shown as a name. */
export const teamName = (team: string | null | undefined): string => (team ? sentence(team) : "");

/* ------------------------------------------------------------------ days */

/** Today as the server writes a day ("2027-01-15"), in this person's own time. */
export function today(): string {
  const d = new Date();
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

/** Move a day by a number of days, staying in the server's form. */
export function shiftDay(iso: string, days: number): string {
  const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** A calendar day from the server: the same day everywhere; the year only when it is not this one. */
export function day(iso: string | null | undefined): string {
  if (!iso) return "—";
  return iso.slice(0, 4) === today().slice(0, 4) ? formatDay(iso, { year: undefined }) : formatDay(iso);
}

/** "December 2026" from "2026-12". */
export const monthName = (period: string): string =>
  formatDay(`${period.slice(0, 7)}-01`, { day: undefined, month: "long", year: "numeric" });

/** Looks like an email address. The server checks again. */
export const isEmail = (s: string): boolean => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(s.trim());

/** The most a month's pay can be before it is a typing slip (the server refuses more). */
export const MAX_PAY_MINOR = 10 ** 13;
/** The most a role's pay range can hold. */
export const MAX_RANGE_MINOR = 2_147_483_647;

/** Where someone on the team stands, as one whole sentence. */
export function standing(e: { status: string; start_date: string; end_date: string | null }): string {
  if (e.status === "onboarding") return `Starts on ${day(e.start_date)}`;
  if (e.status === "leaving") return e.end_date ? `Last day is ${day(e.end_date)}` : "Leaving";
  if (e.status === "left") return e.end_date ? `Left on ${day(e.end_date)}` : "Left";
  return `Here since ${day(e.start_date)}`;
}

/** A role's pay range, one whole sentence per case. */
export function payRange(o: { salary_min_minor: number; salary_max_minor: number; currency: string }): string {
  const from = formatMoney(o.salary_min_minor, o.currency);
  const to = formatMoney(o.salary_max_minor, o.currency);
  if (!o.salary_min_minor && !o.salary_max_minor) return "Pay not set";
  if (!o.salary_min_minor) return `Up to ${to} a month`;
  if (o.salary_min_minor === o.salary_max_minor) return `${to} a month`;
  return `${from} to ${to} a month`;
}
