/** Plain words for what the server sends, and the few date helpers every tab shares. */
import { formatDate, sentence } from "@/lib/format";

/** A day ("2026-12-12") shown without the time zone moving it to the day before. */
export const day = (iso: string | null | undefined, year = false): string =>
  formatDate(
    iso && iso.length === 10 ? `${iso}T12:00:00` : iso,
    year ? { day: "numeric", month: "short", year: "numeric" } : { day: "numeric", month: "short" },
  );

/** A month ("2026-11") as "November 2026". */
export const monthName = (period: string): string =>
  /^\d{4}-\d{2}$/.test(period) ? formatDate(`${period}-15T12:00:00`, { month: "long", year: "numeric" }) : period;

const pad = (n: number) => String(n).padStart(2, "0");
export const isoDay = (d: Date): string => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const today = (): string => isoDay(new Date());
export const periodOf = (d: Date): string => `${d.getFullYear()}-${pad(d.getMonth() + 1)}`;
export const thisMonth = (): string => periodOf(new Date());
export function shiftMonth(period: string, by: number): string {
  const [y, m] = period.split("-").map(Number);
  return periodOf(new Date(y ?? 2000, (m ?? 1) - 1 + by, 1));
}
export const lastMonth = (): string => shiftMonth(thisMonth(), -1);
/** The day after a day, for the server's "up to, not including". */
export function dayAfter(iso: string): string {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + 1);
  return isoDay(d);
}
export function dayBefore(iso: string): string {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() - 1);
  return isoDay(d);
}

type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
type Word = { label: string; tone: Tone };
const word = (map: Record<string, Word>, value: string): Word =>
  map[value] ?? { label: sentence(value), tone: "neutral" };

const BILL: Record<string, Word> = {
  open: { label: "To pay", tone: "warning" },
  approved: { label: "Being paid", tone: "accent" },
  paid: { label: "Paid", tone: "good" },
  void: { label: "Cancelled", tone: "neutral" },
};
export const billStatus = (s: string) => word(BILL, s);

const LINE: Record<string, Word> = {
  unmatched: { label: "To sort", tone: "warning" },
  matched: { label: "Sorted", tone: "good" },
  ignored: { label: "Set aside", tone: "neutral" },
};
export const lineStatus = (s: string) => word(LINE, s);

const CLOSE: Record<string, Word> = {
  proposed: { label: "Waiting for a yes", tone: "warning" },
  closed: { label: "Closed", tone: "good" },
  reopened: { label: "Reopened", tone: "neutral" },
};
export const closeStatus = (s: string) => word(CLOSE, s);

const TAX: Record<string, Word> = {
  ready: { label: "To file", tone: "warning" },
  filed: { label: "Filed", tone: "good" },
};
export const taxStatus = (s: string) => word(TAX, s);

const UPDATE: Record<string, Word> = {
  draft: { label: "Draft", tone: "warning" },
  sent: { label: "Sent", tone: "good" },
};
export const updateStatus = (s: string) => word(UPDATE, s);

/** The month-end checks: what each one says when it is done, and when it is not. */
const CHECKS: Record<string, [done: string, todo: string]> = {
  a_bank_account_is_connected: ["A bank account is added", "Add a bank account"],
  every_bank_line_matched_or_set_aside: [
    "Every bank line of the month is sorted",
    "Some bank lines are not sorted yet",
  ],
  books_agree_with_the_bank: [
    "The bank and the books show the same cash",
    "The bank and the books do not show the same cash",
  ],
  no_draft_invoices_left_in_the_month: [
    "No invoice written in the month is left unsent",
    "An invoice written in the month was never sent",
  ],
};
export const checkWords = (key: string, ok: boolean): string => CHECKS[key]?.[ok ? 0 : 1] ?? sentence(key);

const FOLDERS: Record<string, string> = {
  finance: "Finance",
  legal: "Legal",
  people: "People",
  product: "Product",
  company: "Company",
};
export const FOLDER_KEYS = Object.keys(FOLDERS);
export const folderName = (key: string): string => FOLDERS[key] ?? sentence(key);

/** What a sorted bank line was matched to, as a short phrase. */
export function matchedWords(
  m: { type: string; id: string; label?: string | null },
  names: Record<string, string>,
): string {
  if (m.type === "invoice") return m.label ? `Invoice ${m.label}` : "An invoice";
  if (m.type === "bill") return m.label ? `Bill from ${m.label}` : "A bill";
  if (m.type === "payment") return "A payment already recorded";
  if (m.type === "payout") return "A payout from a payment provider";
  if (m.type === "account") return names[m.id] ?? sentence(m.id);
  return sentence(m.type);
}

const AGES: Record<string, string> = {
  current: "Not due yet",
  "1_30": "1 to 30 days late",
  "31_60": "31 to 60 days late",
  "61_90": "61 to 90 days late",
  over_90: "More than 90 days late",
};
export const ageName = (key: string): string => AGES[key] ?? sentence(key);
/** Youngest debt first, whatever order the server kept them in; ages nobody has named yet go last. */
export function byAge<T>(entries: [string, T][]): [string, T][] {
  const order = Object.keys(AGES);
  const at = (key: string) => (order.includes(key) ? order.indexOf(key) : order.length);
  return [...entries].sort((a, b) => at(a[0]) - at(b[0]));
}
/** A month ("2026-11") in a table heading: "Nov 2026". */
export const monthShort = (period: string): string =>
  /^\d{4}-\d{2}$/.test(period) ? formatDate(`${period}-15T12:00:00`, { month: "short", year: "numeric" }) : period;

const SHEET_GROUPS: Record<string, string> = {
  asset: "What the business owns",
  liability: "What it owes",
  equity: "The owners' part",
};
export const sheetGroup = (kind: string): string => SHEET_GROUPS[kind] ?? sentence(kind);

/** A call that asks the owner first answers with the card to say yes on. */
export const cardPath = (bid: string, decisionId: string): string => `/b/${bid}/decisions/${decisionId}`;
