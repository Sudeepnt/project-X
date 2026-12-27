/** Small signs that stand for a person, a business, a step or a share. Panelo's quiet tones, always beside a word. */
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

const TONES = [
  "bg-tone-violet-bg text-tone-violet-fg",
  "bg-tone-green-bg text-tone-green-fg",
  "bg-tone-blue-bg text-tone-blue-fg",
  "bg-tone-orange-bg text-tone-orange-fg",
  "bg-tone-cyan-bg text-tone-cyan-fg",
  "bg-tone-yellow-bg text-tone-yellow-fg",
];
const letters = (name?: string | null) => {
  const words = (name ?? "").trim().split(/\s+/).filter(Boolean);
  return ((words[0]?.[0] ?? "") + (words.length > 1 ? (words[words.length - 1]?.[0] ?? "") : "")).toUpperCase() || "·";
};

/** A person: a round with their first letters. The same name always has the same tone. */
export function Avatar({ name, size = 32, className }: { name?: string | null; size?: number; className?: string }) {
  const n = [...(name ?? "")].reduce((a, c) => a + (c.codePointAt(0) ?? 0), 0);
  return (
    <span
      aria-hidden
      className={cn(
        "flex shrink-0 items-center justify-center rounded-full leading-none font-medium select-none",
        TONES[n % TONES.length],
        className,
      )}
      style={{ width: size, height: size, fontSize: Math.max(10, Math.round(size * 0.36)) }}
    >
      {letters(name)}
    </span>
  );
}

/** A business or a thing: a small square with its first letter. */
export function Tile({ name, size = 32, children }: { name?: string | null; size?: number; children?: ReactNode }) {
  return (
    <span
      aria-hidden
      className="flex shrink-0 items-center justify-center rounded-lg bg-muted text-[13px] leading-none font-semibold text-foreground/80 ring-1 ring-border select-none [&_svg]:size-4"
      style={{ width: size, height: size }}
    >
      {children ?? letters(name).slice(0, 1)}
    </span>
  );
}

/** The steps of a path (a deal's stages) in a fixed order of colours, so a step has the same one everywhere. */
export const STEPS = ["blue", "violet", "yellow", "orange", "cyan", "green"] as const;
export type StepTone = (typeof STEPS)[number] | "none";
export const stepTone = (index: number): StepTone => (index < 0 ? "none" : (STEPS[index % STEPS.length] ?? "none"));
export const stepColor = (tone: StepTone) =>
  tone === "none" ? "var(--muted-foreground)" : `var(--tone-${tone}-solid)`;

export function StepDot({ tone, children }: { tone: StepTone; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span aria-hidden className="size-2 shrink-0 rounded-full" style={{ background: stepColor(tone) }} />
      {children}
    </span>
  );
}

/** A share as a small ring, with the number beside it. */
export function Ring({ share, tone = "blue" }: { share: number; tone?: StepTone }) {
  const s = Math.min(1, Math.max(0, share));
  return (
    <span className="inline-flex items-center gap-1.5 tabular">
      <svg viewBox="0 0 16 16" className="size-3.5 -rotate-90" aria-hidden="true">
        <circle cx="8" cy="8" r="6" fill="none" stroke="var(--accent)" strokeWidth="3" />
        <circle
          cx="8"
          cy="8"
          r="6"
          fill="none"
          stroke={stepColor(tone)}
          strokeWidth="3"
          pathLength={100}
          strokeDasharray={`${s * 100} 100`}
        />
      </svg>
      {Math.round(s * 100)}%
    </span>
  );
}
