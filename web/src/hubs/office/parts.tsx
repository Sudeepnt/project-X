/** Pieces the tabs of this hub share. */
import type { ReactNode } from "react";
import { Badge, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Link } from "@/lib/nav";
import { bpath, useAction, useApi } from "@/lib/queries";
import type { Business, Person } from "./types";
import type { Word } from "./words";

export function Go({ to, search, children }: { to: string; search?: Record<string, string>; children: ReactNode }) {
  return (
    <Link
      to={to as string}
      search={(search ?? {}) as never}
      className="font-medium text-accent underline-offset-4 hover:underline"
    >
      {children}
    </Link>
  );
}
/** A link the registry wrote ("/b/x/legal?tab=settings"), split so the router keeps what follows the question mark. */
export function GoPath({ path, children }: { path: string; children: ReactNode }) {
  const [to, query] = path.split("?");
  return (
    <Go to={to ?? path} search={Object.fromEntries(new URLSearchParams(query ?? ""))}>
      {children}
    </Go>
  );
}
export function Out({ href, children, download }: { href: string; children: ReactNode; download?: boolean }) {
  return (
    <a
      href={href}
      target={download ? undefined : "_blank"}
      rel="noreferrer"
      download={download || undefined}
      className="font-medium text-accent underline-offset-4 hover:underline"
    >
      {children}
    </a>
  );
}

export const officePath = (bid: string) => `/b/${bid}/office`;
export const decisionPath = (bid: string, id: string) => `/b/${bid}/decisions/${id}`;

export function Pill({ word }: { word: Word }) {
  return (
    <Badge tone={word.tone} className="tracking-normal">
      {word.label}
    </Badge>
  );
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

/** Nothing has happened yet, and the screen says so. */
export function WaitingNote({ bid, id, children }: { bid: string; id: string; children: ReactNode }) {
  return (
    <Notice tone="warning">
      <span className="font-medium">Waiting for your yes.</span> {children}{" "}
      <Go to={decisionPath(bid, id)}>Open the card</Go>
    </Notice>
  );
}

/* ------------------------------------------------------------------ reading and writing */

/** What a change here can touch. */
export const officePaths = (bid: string): string[] => [
  bpath(bid, "/admin"),
  bpath(bid, "/decisions"),
  bpath(bid, "/cockpit"),
];

/**
 * A tick or a yes is carried out a few seconds later in the background, so the lists are read again a few times.
 * This goes on when the line that was ticked is no longer on screen: the list it was in still is.
 */
export function useRefreshSoon(bid: string): () => void {
  const poke = useAction(async () => undefined, { invalidate: officePaths(bid) });
  return () => {
    for (const ms of [1500, 4000, 9000, 20000]) setTimeout(() => poke.mutate(), ms);
  };
}

/** Tick off a task a person did by hand (an account set up, seats cut), with what they noted. */
export function useTick(bid: string, success: string, onDone?: () => void) {
  const soon = useRefreshSoon(bid);
  return useAction(
    (v: { decision: string; result?: Record<string, unknown> }) =>
      api.post(bpath(bid, `/decisions/${v.decision}/approve`), v.result ? { result: v.result } : {}),
    {
      invalidate: officePaths(bid),
      success,
      onSuccess: () => {
        soon();
        onDone?.();
      },
    },
  );
}

/** The office's own two settings live with the business's others and are saved whole, so nothing beside them is lost. */
export function useOfficeSettings(bid: string) {
  const path = bpath(bid, "");
  const business = useApi<Business>(path);
  const save = useAction(
    async (patch: Record<string, unknown>) => {
      const now = await api.get<Business>(path);
      return api.patch(path, { settings: { admin: { ...now.settings.admin, ...patch } } });
    },
    { invalidate: [bpath(bid, "")], success: "Saved" },
  );
  return { settings: business.data?.settings.admin ?? {}, ready: !!business.data, save };
}

/** The team, for choosing a person. Those who left are offered only where that makes sense. */
export function usePeople(bid: string) {
  return useApi<{ items: Person[] }>(bpath(bid, "/people/employees"));
}
export function PersonSelect({
  bid,
  id,
  value,
  onChange,
  none,
  withLeft,
}: {
  bid: string;
  id: string;
  value: string;
  onChange: (id: string) => void;
  /** The words for "nobody". Left out: someone must be chosen. */
  none?: string;
  withLeft?: boolean;
}) {
  const people = usePeople(bid);
  const all = [...(people.data?.items ?? [])].sort((a, b) => a.name.localeCompare(b.name));
  const here = all.filter((p) => p.status !== "left" || p.id === value);
  const left = withLeft ? all.filter((p) => p.status === "left" && p.id !== value) : [];
  return (
    <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{none ?? (people.data ? "Choose a person" : "Loading the team")}</option>
      {here.map((p) => (
        <option key={p.id} value={p.id}>
          {p.role ? `${p.name}, ${p.role}` : p.name}
        </option>
      ))}
      {left.length ? (
        <optgroup label="Left the business">
          {left.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </optgroup>
      ) : null}
    </Select>
  );
}
