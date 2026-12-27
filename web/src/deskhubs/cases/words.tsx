/** Plain words for what the server sends; anything it adds later is still shown, in words. */
import type { ReactNode } from "react";
import { Badge } from "@/components/ui";
import { cn } from "@/lib/cn";
import { sentence } from "@/lib/format";

type Tone = "neutral" | "accent" | "good" | "warning" | "critical";

/** The kinds of licensed work there are to join as. The server refuses any other. */
export const KINDS: [value: string, label: string][] = [
  ["accounting", "Accountant"],
  ["tax", "Tax adviser"],
  ["payroll", "Payroll specialist"],
  ["legal", "Lawyer"],
  ["hr", "HR adviser"],
  ["design", "Designer"],
  ["web", "Web agency"],
  ["engineering", "Engineer"],
  ["security", "Security specialist"],
];
export const kindWord = (kind: string) => KINDS.find(([k]) => k === kind)?.[1] ?? sentence(kind);

const HOW: Record<number, [label: string, say: string]> = {
  1: ["Check one thing", "Read it, correct it if needed, and sign it."],
  2: ["Look after it every month", "New cases of your kind from this business come straight to you."],
  3: ["Do it all", "Take the whole matter from start to end, and sign when it is done."],
};
export const howWord = (c: { tier: number; tier_name: string }) => HOW[c.tier]?.[0] ?? sentence(c.tier_name);
export const howSay = (tier: number) => HOW[tier]?.[1] ?? "";

export function CaseBadge({ status }: { status: string }) {
  const words: Record<string, [string, Tone]> = {
    quoted: ["They are reading your price", "neutral"],
    accepted: ["Yours to do", "accent"],
    signed_off: ["Signed", "good"],
    filed: ["Signed and done", "good"],
    returned: ["Handed back", "neutral"],
    ended: ["Ended", "neutral"],
    cancelled: ["Withdrawn by them", "neutral"],
  };
  const [label, tone] = words[status] ?? [sentence(status), "neutral" as Tone];
  return <Badge tone={tone}>{label}</Badge>;
}

/** "IN" → "India", in the reader's own language; the code itself when it is not a country we can name. */
export function countryName(code: string): string {
  try {
    return new Intl.DisplayNames(undefined, { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

export function Note({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cn("rounded-xl bg-muted px-3.5 py-2.5 text-sm text-foreground/80", className)}>{children}</p>;
}

export function Written({ label, children }: { label: string; children: string }) {
  return (
    <div className="mb-4 last:mb-0">
      <p className="text-[13px] font-medium text-foreground/80">{label}</p>
      <p className="mt-1 text-sm leading-relaxed break-words whitespace-pre-wrap">{children}</p>
    </div>
  );
}
