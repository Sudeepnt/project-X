/** Plain words for what the server sends. Anything unknown is still shown, in words, with a quiet badge. */
import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDate, sentence } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { workPath } from "./links";

type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
type Words = Record<string, [label: string, tone: Tone]>;

const JOB: Words = {
  active: ["Under way", "accent"],
  on_hold: ["On hold", "warning"],
  done: ["Finished", "good"],
};
const TICKET: Words = {
  open: ["To answer", "accent"],
  waiting: ["Waiting for the customer", "neutral"],
  solved: ["Solved", "good"],
};
const PRIORITY: Words = {
  urgent: ["Urgent", "critical"],
  high: ["High", "warning"],
  normal: ["Normal", "neutral"],
  low: ["Low", "neutral"],
};
const ORDER: Words = {
  draft: ["Waiting for your yes", "warning"],
  sent: ["Sent", "accent"],
  delivered: ["Delivered", "good"],
  cancelled: ["Not ordered", "neutral"],
};
const BAND: Words = {
  red: ["At risk", "critical"],
  amber: ["Watch", "warning"],
  green: ["Fine", "good"],
};
const RENEWAL: Words = {
  open: ["Open", "accent"],
  renewed: ["Renewed", "good"],
  lost: ["Lost", "critical"],
};
const GAP: Words = {
  open: ["No article yet", "warning"],
  closed: ["Covered", "good"],
};
const KIND: Record<string, string> = {
  question: "Question",
  problem: "Problem",
  feature: "Feature request",
  bug: "Bug",
  billing: "Billing",
};
const CHANNEL: Record<string, string> = { email: "Email", chat: "Chat", phone: "Phone" };
const CATEGORY: Record<string, string> = { cost: "Job cost", software: "Software", other: "Other" };
const BILLING: Record<string, string> = {
  full: "One invoice when the deal is won",
  milestones: "An invoice for each key step when it is done",
};

function WordBadge({ words, value }: { words: Words; value: string }) {
  const [label, tone] = words[value] ?? [sentence(value), "neutral" as Tone];
  return <Badge tone={tone}>{label}</Badge>;
}
type V = { value: string };
export const JobBadge = ({ value }: V) => <WordBadge words={JOB} value={value} />;
export const TicketBadge = ({ value }: V) => <WordBadge words={TICKET} value={value} />;
export const PriorityBadge = ({ value }: V) => <WordBadge words={PRIORITY} value={value} />;
export const OrderBadge = ({ value }: V) => <WordBadge words={ORDER} value={value} />;
export const BandBadge = ({ value }: V) => <WordBadge words={BAND} value={value} />;
export const RenewalBadge = ({ value }: V) => <WordBadge words={RENEWAL} value={value} />;
export const GapBadge = ({ value }: V) => <WordBadge words={GAP} value={value} />;

const word = (words: Record<string, string>) => (value: string | null | undefined) =>
  value ? (words[value] ?? sentence(value)) : "";
export const kindWord = word(KIND);
export const channelWord = word(CHANNEL);
export const categoryWord = word(CATEGORY);
export const billingWord = word(BILLING);

/* ------------------------------------------------------------------ dates and hours */

/** Today as the server writes a day ("2027-01-15"), in this person's own time. */
export function today(): string {
  const d = new Date();
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

/** A calendar day from the server ("2027-01-15"): the same day everywhere; the year only when it is not this one. */
export function day(iso: string | null | undefined): string {
  if (!iso) return "—";
  const sameYear = iso.slice(0, 4) === today().slice(0, 4);
  return formatDate(iso.slice(0, 10), {
    day: "numeric",
    month: "short",
    year: sameYear ? undefined : "numeric",
    timeZone: "UTC",
  });
}

/** Move a day by a number of days, staying in the server's form. */
export function shiftDay(iso: string, days: number): string {
  const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

const hourFormat = new Intl.NumberFormat(undefined, {
  style: "unit",
  unit: "hour",
  unitDisplay: "short",
  maximumFractionDigits: 1,
});
const minuteFormat = new Intl.NumberFormat(undefined, { style: "unit", unit: "minute", unitDisplay: "short" });
/** "40 hr". */
export const hours = (n: number): string => hourFormat.format(n);
/** Logged minutes as a person reads them: "45 min", "2.5 hr". */
export const duration = (minutes: number): string =>
  minutes < 60 ? minuteFormat.format(minutes) : hourFormat.format(minutes / 60);

/* ------------------------------------------------------------------ small pieces several tabs share */

/** A link inside the app, in the accent colour. The address may carry its own "?tab=…". */
export function Go({ to, className, children }: { to: string; className?: string; children: ReactNode }) {
  const [path, query] = to.split("?");
  const search = query ? Object.fromEntries(new URLSearchParams(query)) : undefined;
  return (
    <Link
      to={path as string}
      search={search as never}
      className={cn("font-medium text-accent underline-offset-4 hover:underline", className)}
    >
      {children}
    </Link>
  );
}

/** Go to an address inside the app (it may carry its own "?tab=…"). */
export function useGo(): (to: string, replace?: boolean) => void {
  const navigate = useNavigate();
  return (to, replace = false) => {
    const [path, query] = to.split("?");
    navigate({
      to: path as string,
      search: (query ? Object.fromEntries(new URLSearchParams(query)) : {}) as never,
      replace,
    });
  };
}

/** Something that has not happened yet because it waits for the founder: said plainly, with the way to the card. */
export function WaitingForYes({ bid, decisionId, children }: { bid: string; decisionId: string; children: ReactNode }) {
  return (
    <p className="rounded-[12px] bg-[var(--warning-soft)] px-3.5 py-2.5 text-[14px]">
      <span className="font-medium">Waiting for your yes.</span> {children}{" "}
      <Go to={`/b/${bid}/decisions/${decisionId}`}>Open the decision</Go>
    </p>
  );
}

/** A quiet note inside a card. */
export function Note({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cn("rounded-[12px] bg-fill-2 px-3.5 py-2.5 text-[14px] text-text-2", className)}>{children}</p>;
}

/** A bar: how much of something is used. Over the top turns it red; the words beside it say the same. */
export function Bar({ value, of, over }: { value: number; of: number; over?: boolean }) {
  const share = of > 0 ? Math.min(1, Math.max(0, value / of)) : value > 0 ? 1 : 0;
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-fill" aria-hidden>
      <div
        className={cn("h-full rounded-full", over ? "bg-critical" : "bg-accent-fill")}
        style={{ width: `${Math.round(share * 100)}%` }}
      />
    </div>
  );
}

/** "Back to …" above one record. */
export function Back({ bid, tab, children }: { bid: string; tab: string; children: ReactNode }) {
  return (
    <Go to={workPath(bid, tab)} className="mb-3 inline-flex items-center gap-1.5 text-[14px]">
      <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
      {children}
    </Go>
  );
}
