import { formatDay, formatMoney, sentence } from "@/lib/format";
import type { Listing, Rule } from "./types";

export const MARKET = "/api/v1/marketplace";

const MOST: Record<string, string> = {
  draft: "Only prepares it. A person does it.",
  ask_first: "Does it only after the owner says yes, each time.",
  run_and_tell: "Can earn the right to do it and tell the owner after.",
  run: "Can earn the right to do it by itself.",
};
export const mostWord = (most: string): string => MOST[most] ?? sentence(most);

const EXPERT: Record<string, string> = {
  tax: "A tax expert",
  payroll: "A payroll expert",
  legal: "A lawyer",
  accounting: "An accountant",
};
export const expertWord = (kind: string): string => EXPERT[kind] ?? sentence(kind);

export const priceWord = (l: Pick<Listing, "price_minor" | "currency">): string =>
  l.price_minor ? `${formatMoney(l.price_minor, l.currency)} a month` : "Free";

export function countryName(code: string): string {
  try {
    return new Intl.DisplayNames(undefined, { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

/** When a rule for a return or a payment comes round, from the one schedule it carries. */
export function whenWord(r: Partial<Rule>): string {
  if (r.monthly_day) return `Every month, by day ${r.monthly_day}`;
  if (r.quarterly_offset_days) return `Every quarter, within ${r.quarterly_offset_days} days after it ends`;
  if (r.yearly?.length) {
    const days = r.yearly.map(([month, day]) =>
      formatDay(`2001-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`, {
        weekday: undefined,
        year: undefined,
        day: "numeric",
        month: "long",
      }),
    );
    return `Every year, on ${days.join(" and ")}`;
  }
  return "";
}

const DEPARTMENT: Record<string, string> = {
  gtm: "Go-to-market",
  ops: "Operations",
  legal: "Legal and admin",
  compliance: "Tax and compliance",
};
export const departmentWord = (key: string): string => DEPARTMENT[key] ?? sentence(key);

/** "2026-12" as "December 2026". */
export const monthWord = (period: string): string =>
  new Date(`${period}-15T12:00:00Z`).toLocaleDateString(undefined, { month: "long", year: "numeric" });
