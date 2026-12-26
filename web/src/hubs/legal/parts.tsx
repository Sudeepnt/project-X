/** Pieces the tabs of this hub share. */
import { ArrowLeft, Check, Copy } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Badge, Button, Input, Skeleton } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Link } from "@/lib/nav";
import { bpath, gpath, useAction, useApi } from "@/lib/queries";
import type { Card } from "./types";
import type { Word } from "./words";

/* ------------------------------------------------------------------ links */

/** A link to a page of the app, with what goes after the question mark kept apart. */
export function Go({
  to,
  search,
  className,
  children,
}: {
  to: string;
  search?: Record<string, string>;
  className?: string;
  children: ReactNode;
}) {
  return (
    <Link
      to={to as string}
      search={(search ?? {}) as never}
      className={className ?? "font-medium text-accent underline-offset-4 hover:underline"}
    >
      {children}
    </Link>
  );
}

/** A link that leaves the app (a public page, a download). */
export function Out({ href, children, className }: { href: string; children: ReactNode; className?: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={className ?? "font-medium text-accent underline-offset-4 hover:underline"}
    >
      {children}
    </a>
  );
}

export const decisionPath = (bid: string, id: string) => `/b/${bid}/decisions/${id}`;
export const hubPath = (bid: string, id?: string) => `/b/${bid}/legal${id ? `/${id}` : ""}`;

export function BackLink({ bid, tab, label }: { bid: string; tab: string; label: string }) {
  return (
    <p className="mb-3">
      <Go
        to={hubPath(bid)}
        search={{ tab }}
        className="inline-flex items-center gap-1.5 text-[14px] font-medium text-text-2 hover:text-text"
      >
        <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
        {label}
      </Go>
    </p>
  );
}

export function Pill({ word, className }: { word: Word; className?: string }) {
  return (
    <Badge tone={word.tone} className={cn("tracking-normal", className)}>
      {word.label}
    </Badge>
  );
}

/** A calm line: something to know, with one way forward. */
export function Notice({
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
        "mb-4 rounded-[14px] px-4 py-3 text-[14px]",
        tone === "neutral" && "bg-fill-2 text-text-2",
        tone === "warning" && "bg-[var(--warning-soft)] text-text",
        tone === "critical" && "bg-[var(--critical-soft)] text-text",
        tone === "good" && "bg-[var(--good-soft)] text-text",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** "Waiting for your yes", with the way to the card. Nothing has happened yet, and the screen says so. */
export function WaitingNote({ bid, id, children }: { bid: string; id: string; children: ReactNode }) {
  return (
    <Notice tone="warning">
      <span className="font-medium">Waiting for your yes. </span>
      {children} <Go to={decisionPath(bid, id)}>Open the card</Go>
    </Notice>
  );
}

/** Words to read: a contract, a policy. Line breaks kept, long lines wrapped. */
export function Reading({ text, tall, className }: { text: string; tall?: boolean; className?: string }) {
  return (
    <div
      // A person may need to scroll this with the keyboard.
      // biome-ignore lint/a11y/noNoninteractiveTabindex: a scrolling region must be reachable by keyboard
      tabIndex={0}
      className={cn(
        "overflow-y-auto rounded-[14px] bg-fill-2 px-4 py-3 text-[14px] leading-relaxed break-words whitespace-pre-wrap text-text focus-visible:outline-2 focus-visible:outline-accent",
        tall ? "max-h-[32rem]" : "max-h-72",
        className,
      )}
    >
      {text}
    </div>
  );
}

/* ------------------------------------------------------------------ lists */

/** What `useApi` gives back, for a section that is handed a read made by its parent. */
export type Read<T> = ReturnType<typeof useApi<T>>;

interface ListLike<T> {
  rows: T[] | undefined;
  error: unknown;
  refetch: () => unknown;
}

/** Loading rows, then "try again", then the rows: for a list read with useList. */
export function ListLoaded<T>({ list, children }: { list: ListLike<T>; children: (rows: T[]) => ReactNode }) {
  if (list.error)
    return (
      <div className="m-5 rounded-[14px] bg-[var(--critical-soft)] px-4 py-3 text-[14px] text-critical">
        {errorMessage(list.error)}{" "}
        <button type="button" className="font-medium underline" onClick={() => list.refetch()}>
          Try again
        </button>
      </div>
    );
  if (list.rows === undefined)
    return (
      <div className="space-y-2 p-5" aria-busy>
        <Skeleton className="h-10" />
        <Skeleton className="h-10" />
        <Skeleton className="h-10" />
      </div>
    );
  return <>{children(list.rows)}</>;
}

/* ------------------------------------------------------------------ cards (things that wait for a yes, or for a person) */

/** Everything this hub reads, and the cards. */
export const legalPaths = (bid: string): string[] => [
  bpath(bid, "/legal"),
  bpath(bid, "/compliance"),
  bpath(bid, "/decisions"),
  bpath(bid, "/cockpit"),
  gpath(bid, "/compliance"),
];

/**
 * A yes, or "I have done it", is carried out a few seconds later in the background, so the lists are read
 * again a few times afterwards. Returns the function to call once it has been given.
 */
export function useRefreshSoon(bid: string): () => void {
  const poke = useAction(async () => undefined, { invalidate: legalPaths(bid) });
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  return () => {
    for (const ms of [1500, 4000, 9000, 20000, 40000]) timers.current.push(setTimeout(() => poke.mutate(), ms));
  };
}

/** Finish a task a person does by hand (signed on paper, filed, renewed), with what they noted. */
export function useDone(bid: string, success: string, onDone?: () => void) {
  const soon = useRefreshSoon(bid);
  return useAction(
    (v: { id: string; result?: Record<string, unknown> }) =>
      api.post(bpath(bid, `/decisions/${v.id}/approve`), v.result ? { result: v.result } : {}),
    {
      invalidate: legalPaths(bid),
      success,
      onSuccess: () => {
        soon();
        onDone?.();
      },
    },
  );
}

/** Where a card stands ("pending", "rejected", "executed"), or nothing while it is being read. */
export function useCard(bid: string, id: string | null | undefined): Card | undefined {
  return useApi<Card>(id ? bpath(bid, `/decisions/${id}`) : null).data;
}

/* ------------------------------------------------------------------ small inputs */

export function CopyButton({ text, label, done }: { text: string; label: string; done: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      size="sm"
      icon={copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          toast.success(done);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          toast.error("Your browser didn't allow copying. Select the text and copy it yourself.");
        }
      }}
    >
      {label}
    </Button>
  );
}

/** A whole number typed by a person; empty stays empty. */
export function NumberInput({
  id,
  value,
  onChange,
  min,
  max,
  required,
}: {
  id?: string;
  value: string;
  onChange: (v: string) => void;
  min: number;
  max: number;
  required?: boolean;
}) {
  return (
    <Input
      id={id}
      inputMode="numeric"
      className="tabular"
      required={required}
      value={value}
      onChange={(e) => onChange(e.target.value.replace(/[^\d]/g, "").slice(0, String(max).length))}
      aria-invalid={value !== "" && (Number(value) < min || Number(value) > max)}
    />
  );
}
export const inRange = (text: string, min: number, max: number): boolean =>
  /^\d+$/.test(text) && Number(text) >= min && Number(text) <= max;
