/** Pieces the tabs of this hub share. */

import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { WhoseYes } from "@/components/review";
import { Badge, Button, EmptyState } from "@/components/ui";
import { AREAS, areaPath, HUBS, recordPath } from "@/hubs/registry";
import { cn } from "@/lib/cn";
import { formatMoney } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { bpath } from "@/lib/queries";
import { hub } from "./meta";
import type { Word } from "./words";

/* ------------------------------------------------------------------ links */

export const hubPath = (bid: string, tab?: string) => areaPath(bid, hub.id, tab);
export const herePath = (bid: string, id: string) => `/b/${bid}/${hub.id}/${id}`;
export const decisionPath = (bid: string, id: string) => recordPath(bid, "decision", id) ?? `/b/${bid}/decisions/${id}`;

const split = (to: string) => {
  const [path, query] = to.split("?");
  return { path: path as string, search: query ? Object.fromEntries(new URLSearchParams(query)) : {} };
};

/** A link inside the app. The address may carry its own "?tab=…". */
export function Go({ to, className, children }: { to: string; className?: string; children: ReactNode }) {
  const { path, search } = split(to);
  return (
    <Link
      to={path as string}
      search={search as never}
      className={className ?? "font-medium text-link underline-offset-4 hover:underline"}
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
    navigate({ to: path as string, search: search as never, replace });
  };
}

/** The page of a part of the business: its hub, or the older page that shows it. */
export function partPath(bid: string, module: string): string | null {
  const home =
    HUBS.find((h) => h.area === module && h.id !== hub.id) ?? AREAS.find((a) => a.area === module && a.id !== hub.id);
  return home ? areaPath(bid, home.id) : null;
}
/** A mistake: the screen that opens it, wherever that is. */
export const mistakePath = (bid: string, id: string) => recordPath(bid, "incident", id) ?? `/b/${bid}/incidents/${id}`;

export function Back({ bid, tab, children }: { bid: string; tab: string; children: ReactNode }) {
  return (
    <p className="mb-3">
      <Go
        to={hubPath(bid, tab)}
        className="inline-flex items-center gap-1.5 text-sm font-medium text-foreground/80 hover:text-foreground"
      >
        <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
        {children}
      </Go>
    </p>
  );
}

/* ------------------------------------------------------------------ words on the page */

export function Pill({ word }: { word: Word }) {
  return (
    <Badge tone={word.tone} className="tracking-normal">
      {word.label}
    </Badge>
  );
}

/** An amount in a tile. It stays on one line, and is shortened on a phone, where the full one runs out of the tile. */
export function Amount({ minor, currency }: { minor: number | null | undefined; currency: string | undefined }) {
  if (!currency || minor == null) return "—";
  return (
    <span className="whitespace-nowrap">
      <span className="sm:hidden">{formatMoney(minor, currency, { compact: true })}</span>
      <span className="hidden sm:inline">{formatMoney(minor, currency)}</span>
    </span>
  );
}

export function Notice({ tone = "neutral", children }: { tone?: "neutral" | "warning" | "good"; children: ReactNode }) {
  return (
    <div
      className={cn(
        "mb-4 rounded-xl px-4 py-3 text-sm",
        tone === "neutral" && "bg-muted text-foreground/80",
        tone === "warning" && "bg-warning/12 text-foreground",
        tone === "good" && "bg-success/10 text-foreground",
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
      <WhoseYes bid={bid} id={id} /> {children} <Go to={decisionPath(bid, id)}>Open the card</Go>
    </Notice>
  );
}

/** How far along something is. The words beside it always say the same. */
export function Bar({ share, tone = "accent" }: { share: number; tone?: "accent" | "good" | "critical" }) {
  const wide = Math.round(Math.min(1, Math.max(0, share)) * 100);
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-accent" aria-hidden>
      <div
        className={cn(
          "h-full rounded-full",
          tone === "good" ? "bg-success" : tone === "critical" ? "bg-destructive" : "bg-primary",
        )}
        style={{ width: `${wide}%` }}
      />
    </div>
  );
}

/** A long explanation or a detail kept out of the way until asked for. */
export function More({ label, children }: { label: string; children: ReactNode }) {
  return (
    <details className="group">
      <summary className="cursor-pointer text-sm font-medium text-link underline-offset-4 hover:underline">
        {label}
      </summary>
      <div className="mt-3">{children}</div>
    </details>
  );
}

export function NotHere({ bid }: { bid: string }) {
  const go = useGo();
  return (
    <EmptyState
      title="This isn't here"
      body="The link may be old, or the record was removed. Everything else is where you left it."
      action={
        <Button variant="primary" onClick={() => go(hubPath(bid))}>
          Go to {hub.title}
        </Button>
      }
    />
  );
}

/** Everything this area reads is worked out from the same records, so a change here can move any of it. */
export const touched = (bid: string) => [bpath(bid, "/strategy"), bpath(bid, "/ceo"), bpath(bid, "/brain")];
