/** The frame of a page a customer sees without signing in: one calm card in the middle, nothing else to click. */
import { CircleAlert, CircleCheck, CircleX, Clock } from "lucide-react";
import type { ReactNode } from "react";
import { Card } from "@/components/ui";
import { BRAND } from "@/lib/brand";

export function PublicShell({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto flex min-h-screen w-full max-w-xl flex-col justify-center px-4 py-10">
      <Card className="overflow-hidden">{children}</Card>
      <p className="mt-4 text-center text-[12.5px] text-muted">Sent with {BRAND.name}</p>
    </main>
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
      <div className={`mb-5 flex size-14 items-center justify-center rounded-full ${className}`}>
        <Icon className="size-7" aria-hidden />
      </div>
      <h1 className="text-[22px] font-bold tracking-[-0.02em]">{title}</h1>
      {children ? <div className="mt-2 max-w-sm text-[15px] text-text-2">{children}</div> : null}
    </div>
  );
}
