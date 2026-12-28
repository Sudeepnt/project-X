/** Plain words for what the server sends. Anything unknown is still shown, in words, with a quiet badge. */
import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { TEAM } from "@/components/review";
import { Badge } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatWait, sentence } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { bpath } from "@/lib/queries";
import { tabPath } from "./links";
import type { Message, Question } from "./types";

type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
type Words = Record<string, [label: string, tone: Tone]>;

const STATUS: Words = {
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
const GAP: Words = {
  open: ["No article yet", "warning"],
  closed: ["Covered", "good"],
};
export const KINDS: Record<string, string> = {
  question: "Question",
  problem: "Problem",
  feature: "Wish",
  bug: "Bug",
  billing: "Billing",
};
export const PRIORITIES = Object.entries(PRIORITY).map(([key, [label]]) => ({ key, label }));
const CHANNEL: Record<string, string> = {
  email: "Email",
  chat: "Chat",
  phone: "Phone",
  website: "Website form",
  help_page: "Your help page",
};
const BY: Record<string, string> = {
  person: "You and your team",
  ai: "Your AI, with a yes",
  projectx: `The ${TEAM}`,
};

function WordBadge({ words, value }: { words: Words; value: string }) {
  const [label, tone] = words[value] ?? [sentence(value), "neutral" as Tone];
  return <Badge tone={tone}>{label}</Badge>;
}
type V = { value: string };
export const StatusWord = ({ value }: V) => <WordBadge words={STATUS} value={value} />;
export const PriorityBadge = ({ value }: V) => <WordBadge words={PRIORITY} value={value} />;
export const GapBadge = ({ value }: V) => <WordBadge words={GAP} value={value} />;

const word = (words: Record<string, string>) => (value: string | null | undefined) =>
  value ? (words[value] ?? sentence(value)) : "";
export const kindWord = word(KINDS);
export const channelWord = word(CHANNEL);
export const byWord = word(BY);

/** Past the time an answer was promised by, and still not answered. */
export const isLate = (q: Pick<Question, "status" | "sla_due_at">): boolean =>
  q.status === "open" && !!q.sla_due_at && new Date(q.sla_due_at).getTime() < Date.now();

/** "In 3 h", "2 h late": how long until, or since, an answer was promised. */
export function promise(due: string): string {
  const minutes = Math.round((new Date(due).getTime() - Date.now()) / 60_000);
  return minutes >= 0 ? `In ${formatWait(Math.max(1, minutes))}` : `${formatWait(-minutes)} late`;
}

/** Whose words these are, for the person reading. */
export function whose(m: Message, me: string | undefined, customer: string | null | undefined): string {
  if (m.direction === "in") return m.author_name || customer || "The customer";
  if (m.author === "ai") return "Your AI";
  if (m.author === "projectx") return m.author_name ? `${m.author_name}, ${TEAM}` : TEAM;
  if (m.author === "system") return "Answered";
  return m.user_id && m.user_id === me ? "You" : m.author_name || "Your team";
}

/** Path prefixes to read again after a change. */
export const refresh = (bid: string, ...paths: string[]) => [
  ...paths.map((p) => bpath(bid, p)),
  bpath(bid, "/cockpit"),
];
export const afterAnswer = (bid: string) =>
  refresh(bid, "/ops/tickets", "/ops/support", "/decisions", "/help", "/wallet");

/* ------------------------------------------------------------------ small pieces several tabs share */

const split = (to: string) => {
  const [path, query] = to.split("?");
  return { path: path as string, search: query ? Object.fromEntries(new URLSearchParams(query)) : undefined };
};

/** A link inside the app. The address may carry its own "?tab=…". */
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
    navigate({ to: path, search: (search ?? {}) as never, replace });
  };
}

/** A quiet note inside a card. */
export function Note({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cn("rounded-xl bg-muted px-3.5 py-2.5 text-sm text-foreground/80", className)}>{children}</p>;
}

/** "Back to …" above one record. */
export function Back({ bid, tab, children }: { bid: string; tab: string; children: ReactNode }) {
  return (
    <Go to={tabPath(bid, tab)} className="mb-3 inline-flex items-center gap-1.5 text-sm">
      <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
      {children}
    </Go>
  );
}
