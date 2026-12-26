import { sentence } from "@/lib/format";

const KIND: Record<string, string> = {
  accounting: "Accountant",
  tax: "Tax adviser",
  payroll: "Payroll specialist",
  legal: "Lawyer",
  hr: "HR adviser",
  design: "Designer",
  web: "Web agency",
  engineering: "Engineer",
  security: "Security specialist",
};
export const kindWord = (kind: string) => KIND[kind] ?? sentence(kind);

/** "IN" → "India", in the reader's own language; the code itself when it is not a country we can name. */
export function countryName(code: string): string {
  try {
    return new Intl.DisplayNames(undefined, { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}
