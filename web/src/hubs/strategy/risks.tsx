/** What could go wrong: what the checks across the business see now, and the list people keep. */
import { Plus, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, Loaded, Section, Stat, Stats, useParam } from "@/components/kit";
import { Button, EmptyState, Switch } from "@/components/ui";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Go, Pill, partPath, touched } from "./parts";
import { NewRisk, RiskSheet } from "./risk-sheet";
import type { FoundRisk, Member, Overview, Risk, Risks } from "./types";
import { partName, riskWord, severityWord } from "./words";

/** What the checks see right now that is not on the list yet. */
function Spotted({ bid, found }: { bid: string; found: FoundRisk[] }) {
  const look = useAction(() => api.post<{ added: number; reopened: number }>(bpath(bid, "/strategy/risks/look")), {
    invalidate: touched(bid),
    success: "On your list. Say who looks after each one.",
  });
  return (
    <Section
      title="Spotted right now"
      subtitle="Found by simple checks that run across the business. They join your list every Monday, or now if you like."
      action={
        <Button size="sm" loading={look.isPending} onClick={() => look.mutate()}>
          Put on my list
        </Button>
      }
      flush
    >
      <ul className="divide-y divide-border border-t border-border">
        {found.map((r) => {
          const home = partPath(bid, r.module);
          return (
            <li key={r.key} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 py-3">
              <div className="min-w-0">
                <p className="text-sm font-medium break-words">{r.message}</p>
                <p className="text-[13px] text-muted-foreground">
                  {home ? <Go to={home}>Open {partName(r.module)}</Go> : partName(r.module)}
                </p>
              </div>
              <Pill word={severityWord(r.severity)} />
            </li>
          );
        })}
      </ul>
    </Section>
  );
}

export function RisksTab({ bid }: { bid: string }) {
  const [closedToo, setClosedToo] = useState(false);
  const [open, setOpen] = useParam("open");
  const [adding, setAdding] = useState(false);
  const list = useApi<Risks>(bpath(bid, `/strategy/risks?include_closed=${closedToo}`));
  // A link can lead to a closed one, and what the checks see may be on the list already.
  const every = useApi<Risks>(bpath(bid, "/strategy/risks?include_closed=true"));
  const members = useApi<Member[]>(bpath(bid, "/members")).data ?? [];
  const now = useApi<Overview>(bpath(bid, "/strategy/overview"));
  const listed = new Set(every.data?.items.filter((r) => r.status !== "closed").map((r) => r.key));
  const fresh = every.data ? (now.data?.risks ?? []).filter((r) => !listed.has(r.key)) : [];
  const shown = open ? every.data?.items.find((r) => r.id === open) : undefined;
  const who = (r: Risk) => {
    if (!r.owner_user_id) return null;
    const m = members.find((x) => x.user_id === r.owner_user_id);
    return m ? m.name || m.email : "Someone who left";
  };
  const columns: Column<Risk>[] = [
    {
      header: "What could go wrong",
      cell: (r) => (
        <span>
          <span className="break-words">{r.title}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">
            {[partName(r.module), r.source === "found" ? "Found by the checks" : "Written by you"]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </span>
      ),
    },
    {
      header: "How serious",
      cell: (r) => (
        <span className="inline-flex items-center gap-2 whitespace-nowrap">
          <Pill word={severityWord(r.severity)} />
          <span className="text-[13px] text-muted-foreground tabular">{r.score} of 25</span>
        </span>
      ),
    },
    { header: "Who looks after it", cell: (r) => who(r) ?? <span className="text-muted-foreground">Nobody yet</span> },
    { header: "Status", cell: (r) => <Pill word={riskWord(r)} /> },
  ];
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Write down a risk
    </Button>
  );
  return (
    <>
      {fresh.length ? <Spotted bid={bid} found={fresh} /> : null}
      <Loaded query={list} rows={3}>
        {({ items, summary }) => (
          <>
            {items.length ? (
              <Stats className="sm:grid-cols-3 lg:grid-cols-3">
                <Stat label="Open" value={formatNumber(summary.open)} />
                <Stat
                  label="Nobody looks after"
                  value={formatNumber(summary.unowned)}
                  tone={summary.unowned ? "warning" : undefined}
                />
                <Stat
                  label="Most serious"
                  value={summary.top_score ? `${summary.top_score} of 25` : "—"}
                  hint="How likely times how bad"
                />
              </Stats>
            ) : null}
            <Section
              title="Your list"
              subtitle="Open one to say what is being done about it and who looks after it."
              action={
                <div className="flex flex-wrap items-center gap-4">
                  <span className="flex items-center gap-2 text-sm text-foreground/80">
                    <Switch checked={closedToo} onCheckedChange={setClosedToo} label="Show closed ones" />
                    <span aria-hidden>Show closed ones</span>
                  </span>
                  {items.length ? add : null}
                </div>
              }
              flush
            >
              <DataTable
                label="What could go wrong"
                rows={items}
                columns={columns}
                rowKey={(r) => r.id}
                onRowClick={(r) => setOpen(r.id)}
                empty={
                  <EmptyState
                    icon={<ShieldAlert className="size-5" aria-hidden />}
                    title="Nothing written down yet"
                    body="What keeps you up at night? A customer who is half your sales, a machine with no spare. The system adds what it finds every Monday; add your own any time."
                    action={add}
                  />
                }
              />
            </Section>
          </>
        )}
      </Loaded>
      {adding ? <NewRisk bid={bid} members={members} onClose={() => setAdding(false)} /> : null}
      {shown ? (
        <RiskSheet key={shown.id} bid={bid} risk={shown} members={members} onClose={() => setOpen(null)} />
      ) : null}
    </>
  );
}
