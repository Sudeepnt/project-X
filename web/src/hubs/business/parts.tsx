/** Pieces the tabs of this hub share. */
import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { Badge, Button } from "@/components/ui";
import { areaById, hubFor, recordPath } from "@/hubs/registry";
import { cn } from "@/lib/cn";
import { formatDateTime, formatDay, formatMoney, formatPercent, sentence } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useApi } from "@/lib/queries";
import { propertyWord, status } from "./words";

/* ------------------------------------------------------------------ links */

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
export const hubPath = (bid: string, id?: string) => `/b/${bid}/business${id ? `/${encodeURIComponent(id)}` : ""}`;
export const decisionPath = (bid: string, id: string) => recordPath(bid, "decision", id) ?? `/b/${bid}/decisions/${id}`;

export function BackLink({ to, search, label }: { to: string; search?: Record<string, string>; label: string }) {
  return (
    <p className="mb-3">
      <Go
        to={to}
        search={search}
        className="inline-flex items-center gap-1.5 text-[14px] font-medium text-text-2 hover:text-text"
      >
        <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
        {label}
      </Go>
    </p>
  );
}

/** Other names the rest of the product uses for a kind on this map, and the other way round. */
const SAME: Record<string, string> = {
  contact: "person",
  customer: "client",
  bill: "expense",
  event: "meeting",
  calendar_event: "meeting",
  contract_obligation: "obligation",
};
const ELSEWHERE: Record<string, string[]> = {
  client: ["contact"],
  person: ["contact"],
  meeting: ["event", "calendar_event"],
  expense: ["bill"],
};
export const onMap = (kind: string): string => SAME[kind] ?? kind;

/** The screen that keeps this record, when it is another area of the product, and what that area is called. */
export function homeOf(bid: string, kind: string, id: string): { to: string; label: string } | null {
  for (const k of [kind, ...(ELSEWHERE[kind] ?? [])]) {
    const hub = hubFor(k);
    const to = hub && hub.id !== "business" ? recordPath(bid, k, id) : null;
    if (hub && to) return { to, label: areaById(hub.id)?.title ?? hub.title };
  }
  return null;
}

/** One record on the map. A customer opens as their whole story, which needs no kind in the address. */
export function ThingLink({
  bid,
  kind,
  id,
  className,
  children,
}: {
  bid: string;
  kind: string;
  id: string;
  className?: string;
  children: ReactNode;
}) {
  const k = onMap(kind);
  return (
    <Go to={hubPath(bid, id)} search={k === "client" || k === "person" ? {} : { kind: k }} className={className}>
      {children}
    </Go>
  );
}

/* ------------------------------------------------------------------ names */

interface Words {
  kinds: Record<string, string>;
  events: Record<string, string>;
  skills: Record<string, string>;
  departments: Record<string, string>;
}
const OURS: Record<string, string> = {
  spine: "Decisions, dates and the AI",
  success: "Looking after customers",
};
export function useWords(bid: string) {
  const words = useApi<Words>(bpath(bid, "/twin/words")).data;
  const last = (key: string) => sentence(key.split(".").slice(1).join(" ") || key);
  return {
    events: words?.events ?? {},
    event: (key: string) => words?.events[key] ?? last(key),
    skill: (key: string) => words?.skills[key] ?? last(key),
    department: (key: string) => OURS[key] ?? words?.departments[key] ?? sentence(key),
    kind: (key: string) => words?.kinds[onMap(key)],
  };
}
export function useNames(bid: string) {
  const members = useApi<{ user_id: string; name: string }[]>(bpath(bid, "/members")).data;
  return (id: string | null) => members?.find((m) => m.user_id === id)?.name ?? "Someone on your team";
}

/* ------------------------------------------------------------------ small pieces */

export function Status({ value }: { value: string | null | undefined }) {
  if (!value) return null;
  const s = status(value);
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

export function Notice({
  tone = "neutral",
  children,
}: {
  tone?: "neutral" | "warning" | "critical" | "good";
  children: ReactNode;
}) {
  return (
    <div
      className={cn(
        "mb-4 rounded-[14px] px-4 py-3 text-[14px]",
        tone === "neutral" && "bg-fill-2 text-text-2",
        tone === "warning" && "bg-[var(--warning-soft)]",
        tone === "critical" && "bg-[var(--critical-soft)]",
        tone === "good" && "bg-[var(--good-soft)]",
      )}
    >
      {children}
    </div>
  );
}

export function MoreButton({ onMore, loading }: { onMore: () => void; loading?: boolean }) {
  return (
    <div className="border-t border-hairline py-3 text-center">
      <Button variant="ghost" size="sm" loading={loading} onClick={onMore}>
        Show more
      </Button>
    </div>
  );
}

/* ------------------------------------------------------------------ what a record holds, made readable */

const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const HIDDEN = /(^|_)(ids?|key|keys|hash|token|secret|currency|correlation|embedding|cursor|etag|sha256|fingerprint)$/;
/** Fields whose value is one of a few words, written the way the server keeps them. */
const WORDS =
  /(^|_)(kind|type|source|status|stage|category|channel|state|mode|provider|method|priority|level|reason|sentiment|billing)$/;
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const MOMENT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

/** One value as a person reads it, or null when it says nothing to them (an id, a structure, nothing at all). */
export function plainValue(name: string, value: unknown, currency?: string | null): string | null {
  if (value === null || value === undefined || value === "" || (HIDDEN.test(name) && name !== "stage_key")) return null;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") {
    if (/(^|_)(minor|cents)$/.test(name)) return formatMoney(value, currency ?? undefined);
    if (/_bp$/.test(name)) return formatPercent(value / 10_000);
    return String(value);
  }
  if (typeof value === "string") {
    if (ID.test(value)) return null;
    if (DAY.test(value)) return formatDay(value);
    if (MOMENT.test(value)) return formatDateTime(value);
    return /^[a-z]+(_[a-z]+)+$/.test(value) || (WORDS.test(name) && /^[a-z]+$/.test(value)) ? sentence(value) : value;
  }
  if (Array.isArray(value)) {
    const parts = value
      .map((v) =>
        v && typeof v === "object" ? lineOf(v as Record<string, unknown>, currency) : plainValue(name, v, currency),
      )
      .filter(Boolean);
    return parts.length ? parts.join("; ") : null;
  }
  return typeof value === "object" ? lineOf(value as Record<string, unknown>, currency) : null;
}
/** A small group of facts in one line: "Description: Beans, Quantity: 2". */
const lineOf = (o: Record<string, unknown>, currency?: string | null): string | null => {
  const parts = Object.entries(o)
    .filter(([, v]) => v === null || typeof v !== "object")
    .map(([k, v]) => [k, plainValue(k, v, currency)] as const)
    .filter(([, v]) => v !== null)
    .map(([k, v]) => `${propertyWord(k)}: ${v}`);
  return parts.length ? parts.join(", ") : null;
};
