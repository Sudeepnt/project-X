/** Pieces the tabs of this hub share. */

import { Check, ChevronDown, Copy, ExternalLink } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { toast } from "sonner";
import { useTab } from "@/components/kit";
import { WhoseYes } from "@/components/review";
import { Badge, Button, EmptyState } from "@/components/ui";
import { cn } from "@/lib/cn";
import { Link } from "@/lib/nav";
import { decisionPath } from "./links";
import type { Word } from "./words";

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
      className={className ?? "font-medium text-link underline-offset-4 hover:underline"}
    >
      {children}
    </Link>
  );
}

/** A link that leaves the app (the website itself): always a new tab, and it says so. */
export function Out({ href, children, className }: { href: string; children: ReactNode; className?: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={cn(
        "inline-flex items-center gap-1 font-medium text-link underline-offset-4 hover:underline",
        className,
      )}
    >
      {children}
      <ExternalLink className="size-3.5 shrink-0" aria-label="Opens in a new tab" />
    </a>
  );
}

/** The same, looking like a button. */
export function OutButton({ href, children, primary }: { href: string; children: ReactNode; primary?: boolean }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={cn(
        "inline-flex h-9 items-center gap-2 rounded-lg px-4 text-sm font-medium",
        primary
          ? "bg-primary text-primary-foreground hover:brightness-110"
          : "bg-accent text-foreground hover:bg-muted",
      )}
    >
      {children}
      <ExternalLink className="size-3.5 shrink-0" aria-label="Opens in a new tab" />
    </a>
  );
}

export function Pill({ word }: { word: Word }) {
  return (
    <Badge tone={word.tone} className="tracking-normal">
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
  tone?: "neutral" | "warning" | "good";
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "mb-4 rounded-xl px-4 py-3 text-sm",
        tone === "warning" && "bg-warning/12 text-foreground",
        tone === "good" && "bg-success/10 text-foreground",
        tone === "neutral" && "bg-muted text-foreground/80",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** "Waiting for your yes", with the way to the request. Nothing has happened yet, and the screen says so. */
export function WaitingNote({ bid, id, children }: { bid: string; id: string; children: ReactNode }) {
  return (
    <Notice tone="warning">
      <WhoseYes bid={bid} id={id} /> {children} <Go to={decisionPath(bid, id)}>Open the request</Go>
    </Notice>
  );
}

/** Copies a piece of text, and says so. */
export function CopyButton({ text, label = "Copy", what }: { text: string; label?: string; what?: string }) {
  const [done, setDone] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => void (timer.current && clearTimeout(timer.current)), []);
  return (
    <Button
      size="sm"
      variant="ghost"
      aria-label={what ? `Copy ${what}` : undefined}
      icon={done ? <Check className="size-3.5" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setDone(true);
          timer.current = setTimeout(() => setDone(false), 1600);
        } catch {
          toast.error("Could not copy. Select the text and copy it by hand.");
        }
      }}
    >
      {done ? "Copied" : label}
    </Button>
  );
}

/** A part most people never open. A real button, so it works by keyboard. */
export function Fold({
  title,
  hint,
  children,
  startOpen,
}: {
  title: string;
  hint?: string;
  children: ReactNode;
  startOpen?: boolean;
}) {
  const [open, setOpen] = useState(!!startOpen);
  const id = useId();
  return (
    <div className="rounded-xl ring-1 ring-border">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between gap-3 rounded-xl px-4 py-3 text-start hover:bg-muted"
      >
        <span className="min-w-0">
          <span className="block text-sm font-medium">{title}</span>
          {hint ? <span className="block text-[13px] text-muted-foreground">{hint}</span> : null}
        </span>
        <ChevronDown
          className={cn("size-4 shrink-0 text-muted-foreground transition-transform", open && "rotate-180")}
          aria-hidden
        />
      </button>
      {open ? (
        <div id={id} className="px-4 pt-1 pb-4">
          {children}
        </div>
      ) : null}
    </div>
  );
}

/** A tab that needs a website, shown before there is one. */
export function NeedsSite({ what }: { what: string }) {
  const [, setTab] = useTab(["site"]);
  return (
    <EmptyState
      title="Make your website first"
      body={what}
      action={
        <Button variant="primary" onClick={() => setTab("site")}>
          Make my website
        </Button>
      }
    />
  );
}

/** A logo the server keeps as drawing text. Shown as a picture, so nothing inside it can run. */
export function LogoImage({ svg, size = 44, alt = "Logo" }: { svg: string; size?: number; alt?: string }) {
  if (!svg?.includes("<svg")) return null;
  return (
    <img
      src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`}
      alt={alt}
      width={size}
      height={size}
      className="shrink-0 rounded-lg bg-muted object-contain ring-1 ring-border"
      style={{ width: size, height: size }}
    />
  );
}

/** How many of how many, as small words under a box. */
export const count = (used: number, max: number): string => `${used} of ${max}`;
