/** Plain words for what the server sends, and the few date helpers every tab shares. An unknown word still reads as words. */
import { formatDate, sentence, timeAgo } from "@/lib/format";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}
const word = (map: Record<string, Word>, key: string): Word => map[key] ?? { label: sentence(key), tone: "neutral" };
const text = (map: Record<string, string>, key: string): string => map[key] ?? sentence(key);

/* ------------------------------------------------------------------ days */

/** A day ("2027-01-07") shown without the time zone moving it to the day before. */
const noon = (iso: string) => (iso.length === 10 ? `${iso}T12:00:00` : iso);
export const day = (iso: string | null | undefined, year = true): string =>
  iso
    ? formatDate(
        noon(iso),
        year ? { day: "numeric", month: "short", year: "numeric" } : { day: "numeric", month: "short" },
      )
    : "—";
const pad = (n: number) => String(n).padStart(2, "0");
export const today = (): string => {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};
/** "in 3 weeks", "2 months ago": how far a day is from today. */
export const fromNow = (iso: string): string => (iso === today() ? "today" : timeAgo(noon(iso)));
export const isPast = (iso: string | null | undefined): boolean => !!iso && iso < today();

export const monthWord = (month: number): string => formatDate(`2024-${pad(month)}-15T12:00:00`, { month: "long" });
export const daysIn = (month: number): number => new Date(2025, month, 0).getDate();
const dayOfYear = (month: number, d: number): string =>
  formatDate(`2024-${pad(month)}-${pad(d)}T12:00:00`, { day: "numeric", month: "long" });

/** What a filing covers: "December 2026", "January to March 2027". A plain date covers nothing more than itself. */
export function periodWords(period: string): string | null {
  if (/^\d{4}-\d{2}$/.test(period)) return formatDate(`${period}-15T12:00:00`, { month: "long", year: "numeric" });
  const q = period.match(/^(\d{4})-Q([1-4])$/);
  if (q) {
    const first = (Number(q[2]) - 1) * 3 + 1;
    return `${monthWord(first)} to ${monthWord(first + 2)} ${q[1]}`;
  }
  return /^\d{4}-\d{2}-\d{2}$/.test(period) ? null : period;
}

/** When a rule comes round, as one sentence. */
export function whenWords(r: {
  monthly_day: number | null;
  quarterly_offset_days: number | null;
  yearly: [number, number][];
}): string {
  if (r.monthly_day) return `Every month, by day ${r.monthly_day} of the month after`;
  if (r.quarterly_offset_days != null)
    return r.quarterly_offset_days === 0
      ? "Every quarter, on the day it ends"
      : `Every quarter, ${r.quarterly_offset_days} days after it ends`;
  if (r.yearly.length) return `Every year: ${r.yearly.map(([m, d]) => dayOfYear(m, d)).join(", ")}`;
  return "No date set";
}

/* ------------------------------------------------------------------ contracts */

export const CONTRACT_KINDS: [string, string][] = [
  ["customer", "Customer"],
  ["supplier", "Supplier"],
  ["employment", "Employment"],
  ["nda", "Confidentiality (NDA)"],
  ["other", "Other"],
];
export const contractKind = (k: string): string => text(Object.fromEntries(CONTRACT_KINDS), k);

const CONTRACT: Record<string, Word> = {
  draft: { label: "Waiting to be signed", tone: "warning" },
  active: { label: "In force", tone: "good" },
  expired: { label: "Ended", tone: "neutral" },
  terminated: { label: "Ended early", tone: "neutral" },
};
export const contractWord = (s: string): Word => word(CONTRACT, s);

export const authorWord = (a: string): string => text({ us: "From you", them: "From the other side" }, a);

const VERSION: Record<string, Word> = {
  open: { label: "To decide", tone: "warning" },
  accepted: { label: "Accepted", tone: "good" },
  superseded: { label: "Replaced", tone: "neutral" },
};
export const versionWord = (s: string): Word => word(VERSION, s);

const VERDICT: Record<string, Word> = {
  kept: { label: "Kept", tone: "good" },
  acceptable: { label: "Fine", tone: "accent" },
  flagged: { label: "Look at this", tone: "warning" },
  removed: { label: "Taken out", tone: "critical" },
  absent: { label: "Not included", tone: "neutral" },
};
export const verdictWord = (s: string): Word => word(VERDICT, s);
const VERDICT_MEANS: Record<string, string> = {
  kept: "The same as your wording, or very nearly. Check the changed lines for a changed number.",
  acceptable: "A wording you said you can live with.",
  flagged: "Changed too far from your wording. Read it before you agree.",
  removed: "A clause you want in every contract is gone.",
  absent: "This clause is not in the text. You marked it as not always needed.",
};
export const verdictMeans = (s: string): string | null => VERDICT_MEANS[s] ?? null;

const SIGNING: Record<string, Word> = {
  draft: { label: "Waiting for your yes", tone: "warning" },
  sent: { label: "Sent, waiting for signatures", tone: "accent" },
  completed: { label: "Everyone signed", tone: "good" },
  void: { label: "Cancelled, the text changed", tone: "neutral" },
};
export const signingWord = (s: string): Word => word(SIGNING, s);

export const promiseKind = (k: string): string =>
  text({ payment: "Payment", delivery: "Delivery", notice: "Notice", renewal: "Renewal", other: "Other" }, k);

/* ------------------------------------------------------------------ deadlines */

const ITEM: Record<string, Word> = {
  upcoming: { label: "Coming up", tone: "neutral" },
  due: { label: "Due now", tone: "warning" },
  filed: { label: "Done", tone: "good" },
  missed: { label: "Missed", tone: "critical" },
  waived: { label: "Does not apply", tone: "neutral" },
};
export const itemWord = (s: string): Word => word(ITEM, s);

export const AREAS: [string, string][] = [
  ["tax", "Tax"],
  ["payroll", "Payroll"],
  ["legal", "Company"],
  ["admin", "Admin"],
];
export const areaWord = (a: string): string => text(Object.fromEntries(AREAS), a);

export const RULE_KINDS: [string, string][] = [
  ["filing", "A filing"],
  ["payment", "A payment"],
  ["year_end", "A year-end form"],
  ["registration", "A registration"],
];
export const ruleKind = (k: string): string => text(Object.fromEntries(RULE_KINDS), k);

/* ------------------------------------------------------------------ trademarks and domains */

export const IP_KINDS: [string, string][] = [
  ["trademark", "Trademark"],
  ["patent", "Patent"],
  ["design", "Design"],
  ["copyright", "Copyright"],
  ["domain", "Domain name"],
];
export const ipKind = (k: string): string => text(Object.fromEntries(IP_KINDS), k);
const IP: Record<string, Word> = {
  filed: { label: "Applied for", tone: "accent" },
  registered: { label: "Registered", tone: "good" },
  lapsed: { label: "Lapsed", tone: "critical" },
};
export const ipWord = (s: string): Word => word(IP, s);

/* ------------------------------------------------------------------ policies and privacy */

export const policyName = (k: string): string =>
  text({ privacy: "Privacy policy", terms: "Terms of service", cookies: "Cookie notice" }, k);

export const requestKind = (k: string): string =>
  text({ export: "A copy of their data", erase: "Erase their data" }, k);
const REQUEST: Record<string, Word> = {
  pending: { label: "In progress", tone: "warning" },
  completed: { label: "Done", tone: "good" },
  not_found: { label: "Nobody found", tone: "neutral" },
};
export const requestWord = (s: string): Word => word(REQUEST, s);

/* ------------------------------------------------------------------ settings and packs */

export const templateName = (k: string): string =>
  text(
    {
      customer: "Customer agreement",
      employment: "Employment agreement",
      nda: "Confidentiality agreement (NDA)",
      demand: "Payment demand letter",
    },
    k,
  );

export const packPart = (k: string): string =>
  text(
    {
      journal: "Journal lines",
      invoices: "Invoices",
      bills: "Bills",
      bank: "Bank lines",
      filings: "Tax filings",
      approvals: "Approvals",
    },
    k,
  );
