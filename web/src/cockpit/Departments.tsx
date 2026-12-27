/**
 * Your team: one row per department, as the server reports it. What it needs (its status, why, and how
 * many cards wait for a yes) and what it did (the latest things it carried out). A department's row opens
 * the hub that claimed it with `area` in its `meta.ts`.
 */
import { ChevronRight } from "lucide-react";
import { Badge, Card, CardHeader, Skeleton } from "@/components/ui";
import { formatNumber, sentence, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useApi } from "@/lib/queries";
import type { Decision } from "@/lib/types";
import { areasOfDepartment } from "./places";
import type { Department } from "./types";

const STATUS: Record<string, { label: string; tone: "good" | "warning" | "critical" }> = {
  on_track: { label: "On track", tone: "good" },
  needs_attention: { label: "Needs a look", tone: "warning" },
  blocked: { label: "Stuck", tone: "critical" },
};
/** The server's own name is shown, except where it is trade talk. */
const PLAIN_NAME: Record<string, string> = { gtm: "Marketing and sales" };
/** Work the server files under one name and reports under another. */
const REPORTS_UNDER: Record<string, string> = { admin: "legal" };
const WEEK = 7 * 864e5;

interface Done {
  count: number;
  /** The page of history did not reach back a whole week, so there may be more. */
  atLeast: boolean;
  latest?: Decision;
}

function doneByDepartment(items: Decision[] | undefined, more: boolean): Record<string, Done> {
  const out: Record<string, Done> = {};
  if (!items?.length) return out;
  const since = Date.now() - WEEK;
  const oldest = items[items.length - 1];
  const reachesBack = !more || (oldest ? new Date(oldest.created_at).getTime() < since : true);
  for (const d of items) {
    const when = d.executed_at ?? d.decided_at;
    if (!when || new Date(when).getTime() < since) continue;
    const first = d.action_type.split(".")[0] ?? "";
    const dept = REPORTS_UNDER[first] ?? first;
    const row = out[dept] ?? { count: 0, atLeast: !reachesBack };
    row.count += 1;
    if (!row.latest || (row.latest.executed_at ?? "") < (d.executed_at ?? "")) row.latest = d;
    out[dept] = row;
  }
  return out;
}

export function Departments({ bid }: { bid: string }) {
  const team = useApi<{ items: Department[] }>(bpath(bid, "/executives"));
  const history = useApi<{ items: Decision[]; next_cursor?: string | null }>(
    bpath(bid, "/decisions?status=executed&limit=100"),
  );
  const done = doneByDepartment(history.data?.items, !!history.data?.next_cursor);
  // Only what did something or needs something is spelled out; the rest is one line, one click away.
  const loud = (d: Department) =>
    d.status !== "on_track" || !!d.decisions_waiting?.count || !!d.why?.length || !!done[d.module];
  const busy = team.data?.items.filter(loud) ?? [];
  const quiet = team.data?.items.filter((d) => !loud(d)) ?? [];
  return (
    <Card>
      <CardHeader title="Your team" subtitle="What each department did lately, and what it needs from you." />
      {team.error ? (
        <p className="px-5 pb-5 text-sm text-muted-foreground">
          The team's report could not be loaded.{" "}
          <button type="button" className="font-medium text-link underline" onClick={() => team.refetch()}>
            Try again
          </button>
        </p>
      ) : !team.data ? (
        <div className="space-y-2 px-5 pb-5">
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
        </div>
      ) : team.data.items.length ? (
        <>
          <DepartmentRows bid={bid} items={busy} done={done} />
          {quiet.length ? (
            <details className="group/quiet border-t border-border">
              <summary className="flex cursor-pointer list-none items-center gap-2 px-5 py-3.5 text-sm text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden">
                <ChevronRight
                  className="size-4 shrink-0 transition-transform group-open/quiet:rotate-90 rtl:rotate-180"
                  aria-hidden
                />
                <span className="min-w-0 flex-1">
                  {busy.length
                    ? quiet.length === 1
                      ? "One other is on track and needs nothing"
                      : `${formatNumber(quiet.length)} others are on track and need nothing`
                    : "All on track. Nothing needs you."}
                </span>
              </summary>
              <DepartmentRows bid={bid} items={quiet} done={done} />
            </details>
          ) : null}
        </>
      ) : (
        <p className="px-5 pb-5 text-sm text-muted-foreground">No departments are running yet.</p>
      )}
    </Card>
  );
}

function DepartmentRows({ bid, items, done }: { bid: string; items: Department[]; done: Record<string, Done> }) {
  return (
    <ul className="divide-y divide-border border-t border-border">
      {items.map((d) => {
        const status = STATUS[d.status];
        const areas = areasOfDepartment(d.module);
        const home = areas[0];
        const did = done[d.module];
        const waiting = d.decisions_waiting?.count ?? 0;
        const name = PLAIN_NAME[d.module] ?? d.title;
        const needs = d.why?.[0];
        return (
          <li key={d.module} className="px-5 py-3.5">
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
              {home ? (
                <Link
                  to={`/b/${bid}/${home.id}` as string}
                  className="group inline-flex min-w-0 items-center gap-1 text-sm font-semibold hover:text-link"
                >
                  <span className="truncate">{name}</span>
                  <ChevronRight className="size-4 shrink-0 text-muted-foreground group-hover:text-link" aria-hidden />
                </Link>
              ) : (
                <span className="text-sm font-semibold">{name}</span>
              )}
              <Badge tone={status?.tone ?? "neutral"}>{status?.label ?? sentence(d.status)}</Badge>
              {waiting ? (
                <Link to={`/b/${bid}/decisions` as string} className="ms-auto">
                  <Badge tone="warning">
                    {waiting === 1 ? "1 waiting for your yes" : `${formatNumber(waiting)} waiting for your yes`}
                  </Badge>
                </Link>
              ) : null}
            </div>
            {needs ? <p className="mt-1 text-sm text-foreground/80">{needs}</p> : null}
            {did ? (
              <p className="mt-1 text-[13px] text-muted-foreground">
                {/* A count only when the history read reaches back the whole week; else just the latest. */}
                {did.atLeast ? null : <span>Done this week: {formatNumber(did.count)}</span>}
                {did.latest ? (
                  <span>
                    {did.atLeast ? "" : " · "}
                    Latest: {did.latest.title} ({timeAgo(did.latest.executed_at ?? did.latest.decided_at)})
                  </span>
                ) : null}
              </p>
            ) : !needs && !waiting ? (
              <p className="mt-1 text-[13px] text-muted-foreground">Nothing needed, nothing done this week.</p>
            ) : null}
            {areas.length > 1 ? (
              <p className="mt-2 flex flex-wrap gap-1.5">
                {areas.map((a) => (
                  <Link
                    key={a.id}
                    to={`/b/${bid}/${a.id}` as string}
                    className="rounded-full bg-muted px-2.5 py-0.5 text-xs font-medium text-foreground/80 hover:bg-accent hover:text-link"
                  >
                    {a.title}
                  </Link>
                ))}
              </p>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
