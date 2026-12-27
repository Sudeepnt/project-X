/** Small pieces every tab of the books uses. */
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import { Button, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Link } from "@/lib/nav";
import { bpath, useAction, useMe } from "@/lib/queries";
import { cardPath, monthName, shiftMonth, thisMonth } from "./words";

/** The business this page is for: its currency and what the person signed in may do there. */
export function useBusiness(bid: string): { currency: string; name: string; role: string | undefined } {
  const me = useMe();
  const b = me.data?.businesses.find((x) => x.id === bid);
  return { currency: b?.currency ?? "USD", name: b?.name ?? "", role: b?.role };
}

/** Everything in the books, and the cards, read again. */
export const booksPaths = (bid: string): string[] => [bpath(bid, "/finance"), bpath(bid, "/decisions")];

/**
 * A yes on a card is carried out a few seconds later, so the lists are read again a few times afterwards.
 * Returns the function to call once the yes (or the undo) has been given.
 */
export function useRefreshSoon(bid: string): () => void {
  const poke = useAction(async () => undefined, { invalidate: booksPaths(bid) });
  return () => {
    for (const ms of [2500, 6000, 12000]) window.setTimeout(() => poke.mutate(), ms);
  };
}

/** Say yes on a card from inside the books (the server checks who may). */
export function useApprove(bid: string, success: string, onDone?: () => void) {
  const soon = useRefreshSoon(bid);
  return useAction(
    (v: { id: string; body?: Record<string, unknown> }) =>
      api.post(bpath(bid, `/decisions/${v.id}/approve`), v.body ?? {}),
    {
      invalidate: booksPaths(bid),
      success,
      onSuccess: () => {
        soon();
        onDone?.();
      },
    },
  );
}

export function Note({
  tone = "neutral",
  children,
  className,
}: {
  tone?: "neutral" | "warning" | "critical" | "good";
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-xl px-4 py-3 text-sm",
        tone === "neutral" && "bg-muted text-foreground/80",
        tone === "warning" && "bg-warning/12 text-warning",
        tone === "critical" && "bg-destructive/10 text-destructive",
        tone === "good" && "bg-success/10 text-success",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** "This waits for a yes", with the way to the card. Never shown as done. */
export function Waiting({ bid, id, children }: { bid: string; id: string; children: ReactNode }) {
  return (
    <Note tone="warning" className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
      <span>{children}</span>
      <Link to={cardPath(bid, id) as never} className="font-medium underline underline-offset-4">
        Open the card
      </Link>
    </Note>
  );
}

/** A link written like the text around it. */
export function TextLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link to={to as never} className="font-medium text-link underline-offset-4 hover:underline">
      {children}
    </Link>
  );
}

/** Pick a month: one back, one forward, or any of the last two years. */
export function MonthPicker({ value, onChange }: { value: string; onChange: (period: string) => void }) {
  const now = thisMonth();
  const months = Array.from({ length: 24 }, (_, i) => shiftMonth(now, -i));
  if (!months.includes(value)) months.push(value);
  return (
    <div className="flex items-center gap-1.5">
      <Button size="icon" variant="ghost" aria-label="The month before" onClick={() => onChange(shiftMonth(value, -1))}>
        <ChevronLeft className="size-4 rtl:rotate-180" aria-hidden />
      </Button>
      <Select
        aria-label="Month"
        className="h-9 w-auto min-w-[11rem] text-sm"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {months.map((m) => (
          <option key={m} value={m}>
            {monthName(m)}
          </option>
        ))}
      </Select>
      <Button
        size="icon"
        variant="ghost"
        aria-label="The month after"
        disabled={value >= now}
        onClick={() => onChange(shiftMonth(value, 1))}
      >
        <ChevronRight className="size-4 rtl:rotate-180" aria-hidden />
      </Button>
    </div>
  );
}

/** A line of help under a section's heading, full width (a heading with a button beside it has no room for one). */
export function Help({ children, flush }: { children: ReactNode; flush?: boolean }) {
  return <p className={cn("-mt-1 mb-3 text-[13px] text-muted-foreground", flush && "px-5")}>{children}</p>;
}

/** A label and an amount on one line, for report tables. */
export function Row({
  label,
  value,
  strong,
  tone,
}: {
  label: ReactNode;
  value: ReactNode;
  strong?: boolean;
  tone?: "critical" | "good";
}) {
  return (
    <div className={cn("flex items-baseline justify-between gap-4 py-2 text-sm", strong && "font-semibold")}>
      <span className={cn("min-w-0", !strong && "text-foreground/80")}>{label}</span>
      <span
        className={cn("shrink-0 tabular", tone === "critical" && "text-destructive", tone === "good" && "text-success")}
      >
        {value}
      </span>
    </div>
  );
}
