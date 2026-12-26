/** Plain words for what the server sends. Anything unknown is still shown, in words, with a quiet badge. */
import { formatDate, formatPercent, sentence } from "@/lib/format";
import type { FirstEmail, Proposal } from "./types";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}
const w = (label: string, tone: Tone = "neutral"): Word => ({ label, tone });
const look = (words: Record<string, Word>, value: string): Word => words[value] ?? w(sentence(value));

const DEAL: Record<string, Word> = { open: w("Open", "accent"), won: w("Won", "good"), lost: w("Lost") };
export const dealWord = (status: string) => look(DEAL, status);

export const DEAL_TYPES: [string, string][] = [
  ["one_time", "One-off"],
  ["retainer", "Every month"],
  ["subscription", "Subscription"],
  ["sponsorship", "Sponsorship"],
  ["renewal", "Renewal"],
  ["upsell", "Extra for a customer you have"],
];
export const dealTypeWord = (v: string) => DEAL_TYPES.find(([k]) => k === v)?.[1] ?? sentence(v);

const PROPOSAL: Record<string, Word> = {
  sent: w("With the customer", "accent"),
  accepted: w("Accepted", "good"),
  declined: w("Declined", "critical"),
  expired: w("Ran out"),
  withdrawn: w("Taken back"),
};
export function proposalWord(p: Pick<Proposal, "status" | "decision_id">): Word {
  if (p.status === "draft") return p.decision_id ? w("Waiting for your yes", "warning") : w("Not sent");
  return look(PROPOSAL, p.status);
}

const EMAIL: Record<string, Word> = {
  sent: w("Sent", "accent"),
  answered: w("They answered", "good"),
  skipped: w("Not sent"),
};
export function emailWord(e: Pick<FirstEmail, "status" | "decision_id">): Word {
  if (e.status === "draft") return e.decision_id ? w("Waiting for your yes", "warning") : w("Not sent");
  return look(EMAIL, e.status);
}

/** What a founder can do about each problem of a deal, in one sentence. */
const ADVICE: Record<string, string> = {
  stale: "Ask where they stand. Then move the deal on, or close it.",
  no_next_step: "A deal without a next step goes quiet. Say what happens next, and when.",
  close_passed: "Ask when they will decide and set that day, or close the deal.",
  no_value: "Put in what it is worth, so your totals are right.",
};
export const adviceFor = (kind: string) => ADVICE[kind] ?? "Open the deal and see what it needs.";

const PARTNER: Record<string, string> = {
  referral: "Sends you customers",
  reseller: "Sells for you",
  integration: "Works alongside you",
};
export const PARTNER_KINDS = Object.entries(PARTNER);
export const partnerKind = (v: string) => PARTNER[v] ?? sentence(v);

const KEEP: Record<string, string> = {
  supplier: "Supplier",
  partner: "Partner",
  referrer: "Sends you work",
  investor: "Investor",
  advisor: "Adviser",
  other: "Someone else",
};
export const KEEP_KINDS = Object.entries(KEEP);
export const keepKind = (v: string) => KEEP[v] ?? sentence(v);

const TEST: Record<string, Word> = {
  running: w("Running", "accent"),
  done: w("Finished", "good"),
  stopped: w("Stopped"),
};
export const testWord = (v: string) => look(TEST, v);

const MOVE: Record<string, string> = {
  wait: "Too early to say",
  raise: "You could charge more",
  lower_or_repackage: "Price is losing you deals",
  hold: "Your prices look right",
};
export const moveWord = (v: string) => MOVE[v] ?? sentence(v);

const FACT_SOURCE: Record<string, string> = {
  "contact record": "From what you noted about them",
  contacts: "From the people you know",
  pipeline: "From your deals",
};
export const factSource = (v: string) =>
  v.startsWith("http") ? "From their website" : (FACT_SOURCE[v] ?? sentence(v));

const CAME_FROM: Record<string, string> = {
  manual: "Added by hand",
  import: "Brought in from a file",
  landing_page: "A sign-up page",
  site: "Your website",
};
export const cameFrom = (v: string) => CAME_FROM[v] ?? sentence(v);

const MADE: Record<string, string> = {
  contract: "Agreement",
  project: "Job",
  meeting: "First meeting",
  invoice: "Invoice",
};
export const madeWord = (v: string) => MADE[v] ?? sentence(v);

/** A share kept in hundredths of a percent, as people read it: 800 is "8%". */
export const share = (bp: number) => formatPercent(bp / 10_000, bp % 100 ? (bp % 10 ? 2 : 1) : 0);
/** "8" or "7.5" typed by a person into hundredths of a percent; null when it isn't a number in range. */
export function toShare(text: string, max: number): number | null {
  const t = text.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return null;
  const bp = Math.round(Number(t) * 100);
  return bp <= max * 100 ? bp : null;
}

/* ------------------------------------------------------------------ days and times on the business's clock */

/** A moment as the business's own clock shows it. */
export function when(iso: string, zone: string | undefined, withTime = true): string {
  const time = withTime ? ({ hour: "numeric", minute: "2-digit" } as const) : {};
  const options = { weekday: "short", day: "numeric", month: "short", ...time } as const;
  try {
    return formatDate(iso, { ...options, timeZone: zone });
  } catch {
    return formatDate(iso, options); // a zone this browser doesn't know
  }
}

/** The day a moment falls on for the business, as a date field wants it ("2026-12-31"). */
export function dayIn(iso: string, zone: string | undefined): string {
  const options = { year: "numeric", month: "2-digit", day: "2-digit" } as const;
  const read = (timeZone?: string) => {
    const f = new Intl.DateTimeFormat("en-u-ca-gregory-nu-latn", { ...options, timeZone });
    const p = Object.fromEntries(f.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
    return `${p.year}-${p.month}-${p.day}`;
  };
  try {
    return read(zone);
  } catch {
    return read();
  }
}

/** Move a day by a number of days, staying in the server's form. */
export function shiftDay(day: string, days: number): string {
  const d = new Date(`${day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}
