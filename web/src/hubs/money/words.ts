/** Plain words for what the server sends. Anything new the server starts sending still reads as words. */
import { formatMoney, formatPercent, sentence } from "@/lib/format";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}

const word = (map: Record<string, Word>, key: string): Word => map[key] ?? { label: sentence(key), tone: "neutral" };

export const WAITING: Word = { label: "Waiting for your yes", tone: "warning" };

const INVOICE: Record<string, Word> = {
  draft: { label: "Draft", tone: "neutral" },
  sent: { label: "Sent", tone: "accent" },
  partially_paid: { label: "Part paid", tone: "accent" },
  overdue: { label: "Overdue", tone: "critical" },
  paid: { label: "Paid", tone: "good" },
  void: { label: "Cancelled", tone: "neutral" },
};
export const invoiceWord = (i: { status: string; decision_id: string | null }): Word =>
  i.status === "draft" && i.decision_id ? WAITING : word(INVOICE, i.status);

const QUOTE: Record<string, Word> = {
  draft: { label: "Not sent", tone: "neutral" },
  sent: { label: "Sent", tone: "accent" },
  accepted: { label: "Accepted", tone: "good" },
  declined: { label: "Declined", tone: "critical" },
  expired: { label: "Expired", tone: "neutral" },
  withdrawn: { label: "Taken back", tone: "neutral" },
};
export const quoteWord = (q: { status: string; decision_id: string | null }): Word =>
  q.status === "draft" && q.decision_id ? WAITING : word(QUOTE, q.status);

const CREDIT: Record<string, Word> = {
  draft: { label: "Not given", tone: "neutral" },
  issued: { label: "Given", tone: "good" },
};
export const creditWord = (c: { status: string; decision_id: string | null }): Word =>
  c.status === "draft" && c.decision_id ? WAITING : word(CREDIT, c.status);

const SUBSCRIPTION: Record<string, Word> = {
  trialing: { label: "Trial", tone: "accent" },
  active: { label: "Active", tone: "good" },
  past_due: { label: "Payment late", tone: "critical" },
  paused: { label: "Paused", tone: "neutral" },
  canceled: { label: "Cancelled", tone: "neutral" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};
export const subscriptionWord = (status: string): Word => word(SUBSCRIPTION, status);

const METER: Record<string, Word> = {
  active: { label: "Charging", tone: "good" },
  off: { label: "Stopped", tone: "neutral" },
};
export const meterWord = (status: string): Word => word(METER, status);

/** How money arrived. The names of payment companies are shown as the server spells the key. */
const CAME: Record<string, string> = {
  manual: "Typed in",
  bank: "From a bank statement",
  paypal: "PayPal",
};
export const cameBy = (provider: string): string => CAME[provider] ?? sentence(provider);

const SOURCE: Record<string, string> = {
  manual: "Written by hand",
  deal: "Drafted when a deal was won",
  quote: "Drafted when a quote was accepted",
  usage: "Drafted from last month's use",
  milestone: "Drafted when a project step was finished",
  partner: "Drafted for a partner deal",
};
export const cameFrom = (source: string): string => SOURCE[source] ?? sentence(source);

/** "18%" from 1800; two decimals only when they are needed. */
export const rateText = (bp: number): string => formatPercent(bp / 10000, bp % 100 === 0 ? 0 : 2);

/** A price that repeats: one whole sentence per case. */
export function everyText(minor: number | null, currency: string | null, interval: string | null): string {
  const money = formatMoney(minor, currency ?? undefined);
  if (interval === "month") return `${money} a month`;
  if (interval === "year") return `${money} a year`;
  return interval ? `${money} every ${sentence(interval).toLowerCase()}` : money;
}
