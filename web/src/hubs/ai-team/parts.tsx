/** Pieces the tabs of this hub share. */
import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui";
import { areaPath, recordPath } from "@/hubs/registry";
import { cn } from "@/lib/cn";
import { formatMoney, formatNumber, formatPercent, sentence } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useApi, useMe } from "@/lib/queries";
import type { Member, Words, WorkDone } from "./types";
import type { Word } from "./words";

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
      className={className ?? "font-medium text-link underline-offset-4 hover:underline"}
    >
      {children}
    </Link>
  );
}
export const hubPath = (bid: string, id?: string) => `/b/${bid}/ai-team${id ? `/${encodeURIComponent(id)}` : ""}`;
export const decisionPath = (bid: string, id: string) => recordPath(bid, "decision", id) ?? `/b/${bid}/decisions/${id}`;
/** One record of the business, whichever area keeps it. */
export const thingPath = (bid: string, id: string) => `${areaPath(bid, "business")}/${id}`;

export function BackLink({ to, search, label }: { to: string; search?: Record<string, string>; label: string }) {
  return (
    <p className="mb-3">
      <Go
        to={to}
        search={search}
        className="inline-flex items-center gap-1.5 text-sm font-medium text-foreground/80 hover:text-foreground"
      >
        <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
        {label}
      </Go>
    </p>
  );
}

/* ------------------------------------------------------------------ names */

/** Other names the map knows a kind by. */
const ON_MAP: Record<string, string> = {
  contact: "person",
  bill: "expense",
  event: "meeting",
  calendar_event: "meeting",
};
const NOTHING: Words = { kinds: {}, events: {}, skills: {}, skill_departments: {}, actions: {}, departments: {} };
export function useWords(bid: string) {
  const words = useApi<Words>(bpath(bid, "/twin/words")).data ?? NOTHING;
  const last = (key: string) => sentence(key.split(".").slice(1).join(" ") || key);
  return {
    skill: (key: string) => words.skills[key] ?? last(key),
    action: (key: string) => words.actions[key] ?? last(key),
    event: (key: string) => words.events[key] ?? last(key),
    department: (key: string) => words.departments[key] ?? sentence(key),
    departmentOf: (skill: string) => words.skill_departments[skill],
    /** Whether the business map can open this kind of record. */
    onMap: (key: string) => key in words.kinds || key in ON_MAP,
    kind: (key: string) => words.kinds[key] ?? sentence(key),
  };
}
export function useMembers(bid: string) {
  const members = useApi<Member[]>(bpath(bid, "/members")).data;
  return {
    members: members ?? [],
    name: (id: string | null | undefined) => members?.find((m) => m.user_id === id)?.name ?? "Someone on your team",
  };
}

/* ------------------------------------------------------------------ small pieces */

export function Pill({ word }: { word: Word }) {
  return <Badge tone={word.tone}>{word.label}</Badge>;
}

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
        "mb-4 rounded-xl px-4 py-3 text-sm",
        tone === "neutral" && "bg-muted text-foreground/80",
        tone === "warning" && "bg-warning/12 text-foreground",
        tone === "critical" && "bg-destructive/10 text-foreground",
        tone === "good" && "bg-success/10 text-foreground",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** Label and number pairs in one quiet line; zeros are left out except the first. */
export function WorkLine({ work, className }: { work: WorkDone; className?: string }) {
  const all: [string, number][] = [
    ["Done", work.done],
    ["Changed by you", work.changed],
    ["Turned down", work.turned_down],
    ["Undone", work.undone],
    ["Did not work", work.failed],
  ];
  const parts = all.filter(([, n], i) => i === 0 || n > 0);
  return (
    <p className={cn("flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-muted-foreground", className)}>
      {parts.map(([label, n]) => (
        <span key={label}>
          {label}: <span className="font-medium text-foreground/80 tabular">{formatNumber(n)}</span>
        </span>
      ))}
    </p>
  );
}

/** What the AI cost, when it cost anything. The server counts it in US dollars, often in parts of a cent. */
export function aiCost(usd: number | undefined): string | null {
  if (!usd) return null;
  return usd < 0.01 ? "Less than a cent of AI" : `${formatMoney(Math.round(usd * 100), "USD")} of AI`;
}

/* ------------------------------------------------------------------ what a card carries, made readable */

const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
/** A field worth showing to a person: not an id, not a switch, not a structure. */
export const readable = (key: string, value: unknown): value is string | number =>
  !/(^|_)(ids?|key|hash|token|currency)$/.test(key) &&
  ((typeof value === "number" && Number.isFinite(value)) ||
    (typeof value === "string" && value.trim() !== "" && !ID.test(value)));
export const isMoney = (key: string) => key.endsWith("_minor") || key.endsWith("_cents");
export const fieldLabel = (key: string): string => sentence(key.replace(/_(minor|cents|bp)$/, ""));
export const shown = (key: string, value: unknown, currency: string | undefined): string =>
  value === null || value === undefined || value === ""
    ? "Nothing"
    : isMoney(key) && typeof value === "number"
      ? formatMoney(value, currency)
      : key.endsWith("_bp") && typeof value === "number"
        ? formatPercent(value / 10_000)
        : String(value);

/** What it would have sent or done: its short facts, then any long text. */
export function Preview({ data: given, currency }: { data: Record<string, unknown> | null; currency?: string }) {
  if (!given) return null;
  // Some work comes wrapped in what it is about ("invoice": its number, total and tax): show those facts too.
  const inside = Object.values(given).filter((v) => v && typeof v === "object" && !Array.isArray(v)) as object[];
  const data: Record<string, unknown> = Object.assign({}, ...inside, given);
  const own = typeof data.currency === "string" ? data.currency : currency;
  const fields = Object.entries(data).filter(([k, v]) => readable(k, v)) as [string, string | number][];
  const long = fields.filter(([, v]) => typeof v === "string" && (v.length > 80 || v.includes("\n")));
  const short = fields.filter((f) => !long.includes(f));
  if (!fields.length) return null;
  return (
    <div className="space-y-2">
      {short.length ? (
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
          {short.map(([k, v]) => (
            <span key={k}>
              <span className="text-muted-foreground">{fieldLabel(k)}: </span>
              {shown(k, v, own)}
            </span>
          ))}
        </p>
      ) : null}
      {long.map(([k, v]) => (
        <div
          key={k}
          className="max-h-60 overflow-y-auto rounded-xl bg-muted px-3.5 py-2.5 text-sm leading-relaxed break-words whitespace-pre-wrap"
        >
          {v}
        </div>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ the person asking */

export function useWho(bid: string) {
  const me = useMe().data;
  const business = me?.businesses.find((b) => b.id === bid);
  return {
    currency: business?.currency,
    owner: business?.role === "owner",
    /** May change things (everyone but a viewer). */
    edits: !!business?.role && business.role !== "viewer",
  };
}
