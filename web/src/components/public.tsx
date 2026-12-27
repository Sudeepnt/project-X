/**
 * The frame of every page someone outside opens from a link, with no sign-in: a customer with a quote, a guest, a
 * buyer. One calm sheet, nothing else to click, and one quiet line saying who made it.
 */
import { CircleAlert, CircleCheck, CircleX, Clock } from "lucide-react";
import type { ReactNode } from "react";
import { Card } from "@/components/ui";
import { cn } from "@/lib/cn";
import { Halftone } from "./halftone";

export function PublicFrame({
  note,
  wide,
  top,
  bare,
  children,
}: {
  /** "Sent with …": who made this page. */
  note: ReactNode;
  wide?: boolean;
  /** A page to read starts at the top; a page with one question sits in the middle. */
  top?: boolean;
  /** The page brings its own sheets. */
  bare?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="relative isolate flex min-h-dvh flex-col overflow-hidden">
      <Halftone className="fixed inset-x-0 bottom-0 -z-10 h-[46dvh] w-full lg:h-[82dvh] text-text opacity-[0.16] [mask-image:linear-gradient(transparent,#000_45%)]" />
      <main
        className={cn(
          "mx-auto flex w-full flex-1 flex-col px-4 sm:px-6",
          wide ? "max-w-3xl" : "max-w-xl",
          top ? "py-8 sm:py-14" : "justify-center py-10",
        )}
      >
        {bare ? (
          children
        ) : (
          <Card className="animate-in overflow-hidden rounded-[22px] shadow-[var(--shadow-md)]">{children}</Card>
        )}
      </main>
      <p className="mx-auto mb-8 w-fit rounded-full bg-panel px-3.5 py-1.5 text-center text-[12.5px] text-muted ring-1 ring-hairline">
        {note}
      </p>
    </div>
  );
}

export type Mood = "good" | "waiting" | "stopped" | "problem";

const MARK: Record<Mood, { icon: typeof CircleCheck; className: string }> = {
  good: { icon: CircleCheck, className: "bg-[var(--good-soft)] text-good" },
  waiting: { icon: Clock, className: "bg-[var(--warning-soft)] text-warning" },
  stopped: { icon: CircleX, className: "bg-fill-2 text-text-2" },
  problem: { icon: CircleAlert, className: "bg-[var(--critical-soft)] text-critical" },
};

/** One clear message: what happened, and what (if anything) to do next. */
export function Message({ mood, title, children }: { mood: Mood; title: string; children?: ReactNode }) {
  const { icon: Icon, className } = MARK[mood];
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      <div className={cn("mb-5 flex size-14 items-center justify-center rounded-full", className)}>
        <Icon className="size-7" aria-hidden />
      </div>
      <h1 className="font-display text-[26px] leading-tight font-semibold tracking-[-0.02em]">{title}</h1>
      {children ? <div className="mt-2.5 max-w-md text-[15px] leading-relaxed text-text-2">{children}</div> : null}
    </div>
  );
}
