const nf = new Intl.NumberFormat(undefined);
const compact = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });

export const formatNumber = (n: number | null | undefined): string => (n == null ? "—" : nf.format(Math.round(n)));
export const formatCompact = (n: number | null | undefined): string => (n == null ? "—" : compact.format(n));

/** Decimals of the currencies that don't have two. The server keeps the same list (kernel/money.py). */
const ZERO = ["CLP", "ISK", "JPY", "KRW", "PYG", "UGX", "VND", "XAF", "XOF"];
const THREE = ["BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"];
export const decimalsOf = (currency: string): number =>
  ZERO.includes(currency) ? 0 : THREE.includes(currency) ? 3 : 2;

/** "1,250.50" typed by a person into the smallest unit the server keeps (paise, cents). Null when it isn't a number. */
export function toMinor(text: string, currency = "USD"): number | null {
  const clean = text.replace(/[,\s]/g, "");
  if (!clean || !/^\d*\.?\d*$/.test(clean)) return null;
  const n = Number(clean);
  return Number.isFinite(n) ? Math.round(n * 10 ** decimalsOf(currency)) : null;
}
export function fromMinor(minor: number | null | undefined, currency = "USD"): string {
  if (minor == null) return "";
  const exp = decimalsOf(currency);
  const value = minor / 10 ** exp;
  return value % 1 === 0 ? String(value) : value.toFixed(exp);
}

export function formatMoney(
  minor: number | null | undefined,
  currency = "USD",
  options?: { compact?: boolean },
): string {
  if (minor == null) return "—";
  const exp = decimalsOf(currency);
  const value = minor / 10 ** exp;
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    notation: options?.compact ? "compact" : "standard",
    maximumFractionDigits: options?.compact ? 1 : value % 1 === 0 ? 0 : exp,
  }).format(value);
}

export function formatPercent(rate: number | null | undefined, digits = 1): string {
  if (rate == null) return "—";
  return `${(rate * 100).toFixed(digits)}%`;
}

const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["year", 31536000],
  ["month", 2592000],
  ["week", 604800],
  ["day", 86400],
  ["hour", 3600],
  ["minute", 60],
];

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "—";
  const seconds = (new Date(iso).getTime() - Date.now()) / 1000;
  for (const [unit, size] of UNITS) {
    if (Math.abs(seconds) >= size) return rtf.format(Math.round(seconds / size), unit);
  }
  return "just now";
}

/** The same where there is room for a word: "now", "12 min", "3 h", "5 days", then the day. */
export function shortAgo(iso: string): string {
  const minutes = Math.floor((Date.now() - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "now";
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 60 * 24) return `${Math.floor(minutes / 60)} h`;
  const days = Math.floor(minutes / 1440);
  return days === 1 ? "1 day" : days < 14 ? `${days} days` : formatDate(iso);
}

export function formatDate(
  iso: string | null | undefined,
  opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" },
): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat(undefined, opts).format(new Date(iso));
}

export function formatDateTime(iso: string | null | undefined): string {
  return formatDate(iso, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export const titleCase = (s: string): string => s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
export const sentence = (s: string): string => {
  const t = s.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
};

/** A calendar day sent without a time ("2026-12-31"): shown as that day everywhere, never shifted by a time zone. */
export function formatDay(day: string | null | undefined, options?: Intl.DateTimeFormatOptions): string {
  if (!day) return "—";
  const d = new Date(`${day.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return day;
  return new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
    ...options,
    timeZone: "UTC",
  }).format(d);
}

/** How long something waits, or waited, no more exact than anybody needs: "20 min", "2 h 5 min", "27 h", "4 days". */
export function formatWait(minutes: number): string {
  if (minutes < 1) return "under a minute";
  if (minutes < 60 * 3) return formatDuration(minutes);
  if (minutes < 60 * 48) return `${formatNumber(minutes / 60)} h`;
  return `${formatNumber(minutes / 1440)} days`;
}

/** Time spent, from minutes: "45 min", "2 h", "3 h 20 min". */
export function formatDuration(minutes: number | null | undefined): string {
  if (minutes == null) return "—";
  const m = Math.round(minutes);
  if (m < 60) return `${m} min`;
  return m % 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m / 60} h`;
}
