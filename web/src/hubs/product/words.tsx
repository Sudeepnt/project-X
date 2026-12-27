/** Plain words for what the server sends. Anything unknown is still shown, in words, with a quiet badge. */
import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui";
import { cn } from "@/lib/cn";
import { sentence } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { departments, productPath } from "./links";
import type { Mistake } from "./types";

type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
type Words = Record<string, [label: string, tone: Tone]>;

const KIND: Record<string, string> = { feature: "Something new", bug: "Problem", chore: "Upkeep" };
const STAGE: Words = {
  idea: ["Idea", "neutral"],
  planned: ["Planned", "accent"],
  building: ["In progress", "accent"],
  shipped: ["Out now", "good"],
  wont_do: ["Not doing", "neutral"],
};
const HOW_BAD: Words = {
  critical: ["Critical", "critical"],
  high: ["Serious", "warning"],
  normal: ["Normal", "neutral"],
  low: ["Small", "neutral"],
};
const MONITOR: Words = {
  up: ["Up", "good"],
  down: ["Down", "critical"],
  unknown: ["Not checked yet", "neutral"],
};
const MISTAKE_KIND: Record<string, string> = {
  reported: "Written down by a person",
  action_failed: "Something the AI tried did not work",
  action_undone: "Something was done and then undone",
  deadline_missed: "A deadline was missed",
  work_gave_up: "Work that runs by itself",
  outage: "A watched address went down",
  backup_failed: "A backup failed",
};
const DEPARTMENT: Record<string, string> = {
  gtm: "Marketing and sales",
  ops: "Work and support",
  finance: "Money",
  people: "Team",
  legal: "Legal",
  compliance: "Tax and official deadlines",
  product: "Product and website",
  strategy: "Plans and strategy",
  network: "Working with other businesses",
  admin: "Office and tools",
  spine: "The system itself",
};

const lookUp = (words: Record<string, string>) => (value: string) => words[value] ?? sentence(value);
export const kindWord = lookUp(KIND);
export const mistakeKindWord = lookUp(MISTAKE_KIND);
export const departmentWord = lookUp(DEPARTMENT);
/** Every part of the business a mistake can belong to: the ones we have words for, and any the app grew since. */
export const departmentOptions = (withSystem = false) =>
  [...new Set([...Object.keys(DEPARTMENT).filter((d) => withSystem || d !== "spine"), ...departments()])].map((d) => ({
    value: d,
    label: departmentWord(d),
  }));

function WordBadge({ words, value }: { words: Words; value: string }) {
  const [label, tone] = words[value] ?? [sentence(value), "neutral" as Tone];
  return <Badge tone={tone}>{label}</Badge>;
}
type V = { value: string };
/** A problem nobody started on is not an "idea". */
export const StageBadge = ({ value, kind }: V & { kind?: string }) =>
  value === "idea" && kind === "bug" ? <Badge>Not started</Badge> : <WordBadge words={STAGE} value={value} />;
export const HowBadBadge = ({ value }: V) => <WordBadge words={HOW_BAD} value={value} />;
export const MonitorBadge = ({ value }: V) => <WordBadge words={MONITOR} value={value} />;

export const KINDS = Object.entries(KIND).map(([value, label]) => ({ value, label }));

/** How big a job is, as the server counts it: 1 (hours) to 5 (weeks). */
export const SIZES = [
  { value: 1, label: "A few hours" },
  { value: 2, label: "A day or two" },
  { value: 3, label: "About a week" },
  { value: 4, label: "A few weeks" },
  { value: 5, label: "A month or more" },
];
export const sizeWord = (n: number) => SIZES.find((s) => s.value === n)?.label ?? String(n);

export const HOW_BAD_CHOICES = [
  { value: "critical", label: "Critical: fix within a day" },
  { value: "high", label: "Serious: fix within 3 days" },
  { value: "normal", label: "Normal: fix within 2 weeks" },
  { value: "low", label: "Small: fix within 2 months" },
];

export function askedWord(requesters: number): string {
  if (requesters <= 0) return "Nobody yet";
  return requesters === 1 ? "1 customer" : `${requesters} customers`;
}

export function fixedWord(days: number): string {
  if (days <= 0) return "The same day";
  return days === 1 ? "In 1 day" : `In ${days} days`;
}

/** How much a mistake counts, 0 to 1. */
export function seriousWord(severity: number): [label: string, tone: Tone] {
  if (severity < 0.34) return ["Small", "neutral"];
  return severity < 0.67 ? ["Medium", "warning"] : ["Serious", "critical"];
}
export function SeriousBadge({ value }: { value: number }) {
  const [label, tone] = seriousWord(value);
  return <Badge tone={tone}>{label}</Badge>;
}

/** The last part of a machine name, in words: "spine.send_email" is "send email". */
const lastPart = (name: string) => (name.split(".").pop() ?? name).replace(/_/g, " ");
export const workWord = (name: string) => sentence(lastPart(name));
/** Work that gave up carries the job's machine name at the end of its title: say it in words. */
export const mistakeTitle = (m: Mistake): string =>
  m.kind === "work_gave_up"
    ? m.title.replace(
        /^.*?([a-z_]+(\.[a-z_]+)+)$/,
        (_, name: string) => `Gave up after several tries: ${lastPart(name)}`,
      )
    : m.title;

/** Why a watched address counts as down. */
export function downReason(error: string | null): string {
  const code = error?.match(/^HTTP (\d+)$/)?.[1];
  if (code) return `It answered with error ${code}.`;
  if (error === "expected text missing") return "It answers, but the words you gave are not on the page.";
  return error ? `${sentence(error)}.` : "It did not answer.";
}

/* ------------------------------------------------------------------ small pieces several tabs share */

const split = (to: string) => {
  const [path, query] = to.split("?");
  return { path: path as string, search: query ? Object.fromEntries(new URLSearchParams(query)) : {} };
};

/** A link inside the app, in the accent colour. The address may carry its own "?tab=…". */
export function Go({ to, className, children }: { to: string; className?: string; children: ReactNode }) {
  const { path, search } = split(to);
  return (
    <Link
      to={path}
      search={search as never}
      className={cn("font-medium text-link underline-offset-4 hover:underline", className)}
    >
      {children}
    </Link>
  );
}

/** Go to an address inside the app (it may carry its own "?tab=…"). */
export function useGo(): (to: string, replace?: boolean) => void {
  const navigate = useNavigate();
  return (to, replace = false) => {
    const { path, search } = split(to);
    navigate({ to: path, search: search as never, replace });
  };
}

export function Note({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cn("rounded-xl bg-muted px-3.5 py-2.5 text-sm text-foreground/80", className)}>{children}</p>;
}

/** "Back to …" above one record. */
export function Back({ bid, tab, children }: { bid: string; tab: string; children: ReactNode }) {
  return (
    <Go to={productPath(bid, tab)} className="mb-3 inline-flex items-center gap-1.5 text-sm">
      <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
      {children}
    </Go>
  );
}

/** A long title from a customer's own words, kept to two lines in a list. */
export function RowTitle({ title, under }: { title: string; under?: ReactNode }) {
  return (
    <span className="block min-w-0 max-w-xl">
      <span className="line-clamp-2 break-words font-medium">{title}</span>
      {under ? <span className="mt-0.5 block text-[13px] font-normal text-muted-foreground">{under}</span> : null}
    </span>
  );
}
