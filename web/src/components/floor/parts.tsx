/** Small pieces both the whole floor and one department use. */
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { formatNumber, timeAgo } from "@/lib/format";
import { type AgentState, type FloorAgent, type OurPerson, type OwnPerson, useFloorLive } from "./data";
import { StateDot } from "./marks";

export { useFloorLive };

const INK: Record<AgentState, string> = {
  working: "text-success",
  needs_you: "text-warning",
  with_us: "text-info",
  waiting: "text-muted-foreground",
  quiet: "text-muted-foreground",
};

/** "● 7 working": a number with its word, and nothing at all when it is nought. */
export function Tally({
  state,
  n,
  children,
  beat,
  className,
}: {
  state: AgentState;
  n: number;
  children: ReactNode;
  beat?: boolean;
  className?: string;
}) {
  if (!n) return null;
  return (
    <span
      className={cn("inline-flex items-center gap-1.5 text-[13px] whitespace-nowrap tabular", INK[state], className)}
    >
      <StateDot state={state} beat={beat} />
      {formatNumber(n)} {children}
    </span>
  );
}

/** A line that fades in when its words change, so a glance sees that something moved. */
export function Fresh({ words, className }: { words: string; className?: string }) {
  return (
    <span key={words} className={cn("animate-in", className)}>
      {words}
    </span>
  );
}

/** What an agent is on, with how long ago when it is over. */
export const lineOf = (a: Pick<FloorAgent, "line" | "at" | "now">) =>
  a.at && !a.now ? `${a.line}, ${timeAgo(a.at)}` : a.line;

export function whereabouts(p: Pick<OurPerson | OwnPerson, "here" | "last_here"> & { away?: boolean }): string {
  if (p.away) return "Away";
  if (p.here) return "Here now";
  return p.last_here ? `Last here ${timeAgo(p.last_here)}` : "Not here yet";
}

export const PART: Record<OurPerson["part"], string> = {
  looks_after: "Looks after you",
  stands_in: "Stands in when they are away",
  helps: "Helps out",
};
