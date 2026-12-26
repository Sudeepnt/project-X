/** Plain words for what the server sends. Anything new the server starts sending still reads as words. */
import {
  formatCompact,
  formatDay,
  formatDuration,
  formatMoney,
  formatNumber,
  formatPercent,
  sentence,
} from "@/lib/format";
import type { Driver, Risk, Target } from "./types";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}
const word = (map: Record<string, Word>, key: string): Word => map[key] ?? { label: sentence(key), tone: "neutral" };

/* ------------------------------------------------------------------ parts of the business */

const PARTS: Record<string, string> = {
  gtm: "Marketing and sales",
  finance: "Money",
  ops: "Work and support",
  people: "People",
  legal: "Contracts and legal",
  compliance: "Tax and deadlines",
  admin: "Office",
  product: "Product and website",
  strategy: "Strategy",
  network: "Village",
  spine: "The platform itself",
};
/** Offered in a form; a risk can be about any of these. */
export const PART_KEYS = Object.keys(PARTS).filter((k) => k !== "spine");
export const partName = (key: string | null | undefined): string => (key ? (PARTS[key] ?? sentence(key)) : "");

/* ------------------------------------------------------------------ statuses */

const TARGET: Record<string, Word> = {
  active: { label: "Not there yet", tone: "neutral" },
  met: { label: "Reached", tone: "good" },
  missed: { label: "Missed", tone: "critical" },
  dropped: { label: "Dropped", tone: "neutral" },
};
export const targetWord = (status: string): Word => word(TARGET, status);

const SEVERITY: Record<string, Word> = {
  high: { label: "High", tone: "critical" },
  medium: { label: "Medium", tone: "warning" },
  low: { label: "Low", tone: "neutral" },
};
export const severityWord = (s: string): Word => word(SEVERITY, s);

const RISK: Record<string, Word> = {
  open: { label: "Open", tone: "accent" },
  mitigating: { label: "Being worked on", tone: "good" },
  accepted: { label: "Living with it", tone: "neutral" },
  closed: { label: "Closed", tone: "neutral" },
};
export function riskWord(r: Pick<Risk, "status" | "review_by">): Word {
  if (r.status !== "accepted" || !r.review_by) return word(RISK, r.status);
  if (r.review_by <= today()) return { label: "Time to look again", tone: "warning" };
  return { label: `Living with it until ${formatDay(r.review_by, { year: undefined })}`, tone: "neutral" };
}
/** 1 to 5, in words; the server keeps the number. */
export const LIKELY = ["Rare", "Unlikely", "Possible", "Likely", "Almost certain"];
export const BAD = ["Minor", "Noticeable", "Serious", "Major", "Severe"];
export const step = (words: string[], n: number): string => words[n - 1] ?? String(n);

const IDEA: Record<string, Word> = {
  running: { label: "Running", tone: "accent" },
  passed: { label: "People want it", tone: "good" },
  failed: { label: "Not enough interest", tone: "critical" },
  stopped: { label: "Stopped", tone: "neutral" },
};
export const ideaWord = (s: string): Word => word(IDEA, s);

const OUTCOME: Record<string, Word> = {
  interested: { label: "Interested", tone: "good" },
  committed: { label: "Said yes", tone: "good" },
  not_interested: { label: "Not interested", tone: "neutral" },
};
export const outcomeWord = (s: string): Word => word(OUTCOME, s);

const FORECAST: Record<string, Word> = {
  open: { label: "Waiting", tone: "accent" },
  hit: { label: "Came true", tone: "good" },
  miss: { label: "Missed", tone: "critical" },
  unmeasurable: { label: "Could not be measured", tone: "neutral" },
};
export const forecastWord = (s: string): Word => word(FORECAST, s);

const DRIVER: Record<string, Word> = {
  measured: { label: "Measured", tone: "good" },
  thin: { label: "Rough guess", tone: "warning" },
  missing: { label: "Not known yet", tone: "neutral" },
};
export const driverWord = (s: string): Word => word(DRIVER, s);

const MOVES: Record<string, string> = {
  revenue: "Touches your income",
  profit: "Touches your profit",
  churn: "Touches keeping customers",
  risk: "Keeps you out of trouble",
};
export const movesWord = (s: string | undefined): string =>
  s ? (MOVES[s] ?? `Touches ${sentence(s).toLowerCase()}`) : "";

export function packWord(p: { status: string; waiting?: boolean }): Word {
  if (p.status === "draft" && p.waiting) return { label: "Waiting for your yes", tone: "warning" };
  return word({ draft: { label: "Not sent", tone: "neutral" }, sent: { label: "Sent", tone: "good" } }, p.status);
}

/* ------------------------------------------------------------------ numbers with their unit */

const months = (n: number) => (n === 1 ? "1 month" : `${formatCompact(n)} months`);
const days = (n: number) => (formatCompact(n) === "1" ? "1 day" : `${formatCompact(n)} days`);
const percent = (n: number) => formatPercent(n, Number.isInteger(Math.round(n * 1000) / 10) ? 0 : 1);

/** A number a target or a forecast is about, as a person says it. */
export function shown(
  value: number | null | undefined,
  unit: string | undefined,
  currency: string | undefined,
): string {
  if (value == null) return "Not reported right now";
  if (unit === "money") return formatMoney(Math.round(value), currency);
  if (unit === "share") return percent(value);
  if (unit === "months") return months(value);
  if (unit === "score") return formatCompact(value);
  return Number.isInteger(value) ? formatNumber(value) : formatCompact(value);
}

/** "5 now, aiming for 3 or fewer." One whole sentence for each case. */
export function targetSentence(t: Target, currency: string): string {
  const aim = shown(t.target, t.unit, currency);
  const down = t.direction === "down";
  if (t.value == null)
    return down
      ? `Aiming for ${aim} or less. This number is not being reported right now.`
      : `Aiming for ${aim} or more. This number is not being reported right now.`;
  const now = shown(t.value, t.unit, currency);
  return down ? `${now} now, aiming for ${aim} or less.` : `${now} now, aiming for ${aim} or more.`;
}

/** The usual value of something that moves the business, with what it is counted in. */
export function driverValue(d: Pick<Driver, "unit" | "currency">, n: number, bare = false): string {
  const money = () => formatMoney(Math.round(n), d.currency ?? undefined, { compact: true });
  switch (d.unit) {
    case "share":
      return percent(n);
    case "minor":
      return money();
    case "minor_per_month":
      return bare ? money() : `${money()} a month`;
    case "minor_per_lead":
      return bare ? money() : `${money()} a lead`;
    case "count_per_week":
      return bare ? formatCompact(n) : `${formatCompact(n)} a week`;
    case "days":
      return bare ? formatCompact(n) : days(n);
    case "hours":
      return formatDuration(n * 60);
    default:
      return `${formatCompact(n)} ${sentence(d.unit).toLowerCase()}`;
  }
}

const CAME_FROM: Record<string, string> = { manual: "added by hand", landing_page: "campaign pages" };
const plain = (key: string) =>
  CAME_FROM[key] ??
  key
    .replace(/^[a-z]+:/, "")
    .replace(/[-_]+/g, " ")
    .trim();
/** Where something came from: "56% campaign pages, 32% added by hand". The biggest three. */
export function madeOf(breakdown: Record<string, number> | undefined): string | null {
  const parts = Object.entries(breakdown ?? {}).filter(([, v]) => typeof v === "number" && v > 0);
  if (parts.length < 2) return null;
  return parts
    .sort((a, b) => b[1] - a[1])
    .slice(0, 3)
    .map(([k, v]) => `${formatPercent(v, 0)} ${plain(k)}`)
    .join(", ");
}

/** A score from 0 to 1, as "98 out of 100". */
export const outOf100 = (n: number | null | undefined): string =>
  n == null ? "—" : `${Math.round(n * 100)} out of 100`;

/* ------------------------------------------------------------------ days, weeks, quarters */

/** Today as the server writes a day, in this person's own time. */
export function today(): string {
  const d = new Date();
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

/** "2026-W52" is the week that starts on Monday 21 December 2026. */
export function mondayOf(week: string): string | null {
  const m = /^(\d{4})-W(\d{2})$/.exec(week);
  if (!m) return null;
  const jan4 = new Date(Date.UTC(Number(m[1]), 0, 4)); // always in week 1
  const day = jan4.getUTCDay() || 7;
  jan4.setUTCDate(jan4.getUTCDate() - day + 1 + (Number(m[2]) - 1) * 7);
  return jan4.toISOString().slice(0, 10);
}
export const isWeek = (s: string) => mondayOf(s) !== null;
export function weekName(week: string): string {
  const monday = mondayOf(week);
  return monday ? `Week of ${formatDay(monday)}` : week;
}

const pad = (n: number) => String(n).padStart(2, "0");
/** "2026-Q4" as "October to December 2026". */
export function quarterName(period: string): string {
  const m = /^(\d{4})-Q([1-4])$/.exec(period);
  if (!m) return period;
  const first = (Number(m[2]) - 1) * 3 + 1;
  const month = (n: number) => formatDay(`${m[1]}-${pad(n)}-01`, { month: "long", day: undefined, year: undefined });
  return `${month(first)} to ${month(first + 2)} ${m[1]}`;
}
export function quarterNow(): string {
  const [y, mo] = today().split("-");
  return `${y}-Q${Math.floor((Number(mo) - 1) / 3) + 1}`;
}
/** This quarter and the ones before it, newest first. */
export function lastQuarters(n: number): string[] {
  const now = quarterNow();
  let y = Number(now.slice(0, 4));
  let q = Number(now.slice(-1));
  const out: string[] = [];
  for (let i = 0; i < n; i++) {
    out.push(`${y}-Q${q}`);
    if (q === 1) {
      q = 4;
      y -= 1;
    } else q -= 1;
  }
  return out;
}
