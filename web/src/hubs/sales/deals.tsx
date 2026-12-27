/** First tab: which deals are slipping and what to do about each, then every deal as a plain list. */
import { CircleAlert, Handshake, Plus } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, Loaded, LoadedList, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Segmented } from "@/components/ui";
import { Ring, StepDot, Tile } from "@/components/ui/marks";
import { api } from "@/lib/api";
import { formatDay, formatMoney } from "@/lib/format";
import { gpath, useAction, useApi, useList } from "@/lib/queries";
import { spath, touched } from "./data";
import { FIX_FOR, type Fix, FixSheet, NewDeal, useCloseDeal } from "./deal-forms";
import { boardPath, ownRecord } from "./links";
import { Go, Pill, SearchBox, useGo } from "./parts";
import { PipelineTop, useSteps } from "./pipeline";
import { WriteProposal } from "./proposal-form";
import type { Deal, FoundIssue, Issue, Overview } from "./types";
import { adviceFor, dealWord, when } from "./words";

export function DealsTab({ bid, info }: { bid: string; info: Overview }) {
  const go = useGo();
  const [adding, setAdding] = useState(false);
  const start = useAction(() => api.post(gpath(bid, "/pipelines"), { key: "sales" }), {
    invalidate: touched(bid),
    success: "Your deals board is ready",
  });
  if (!info.boards)
    return (
      <Section title="Deals">
        <EmptyState
          icon={<Handshake className="size-5" aria-hidden />}
          title="No deals board yet"
          body="A board follows every sale from the first talk to won or lost, and tells you which ones are slipping."
          action={
            <Button variant="primary" loading={start.isPending} onClick={() => start.mutate()}>
              Start a deals board
            </Button>
          }
        />
      </Section>
    );
  return (
    <>
      {info.open_deals || info.closed || info.waiting_for_yes ? <PipelineTop bid={bid} info={info} /> : null}
      <Slipping bid={bid} info={info} onAdd={() => setAdding(true)} />
      <AllDeals bid={bid} info={info} onAdd={() => setAdding(true)} />
      <NewDeal
        bid={bid}
        info={info}
        open={adding}
        onClose={() => setAdding(false)}
        onMade={(d) => go(ownRecord(bid, d.id))}
      />
    </>
  );
}

/* ------------------------------------------------------------------ slipping */

interface Group {
  deal: Deal;
  issues: Issue[];
}
function byDeal(items: FoundIssue[]): Group[] {
  const groups = new Map<string, Group>();
  for (const i of items) {
    const g = groups.get(i.deal_id) ?? { deal: i.deal, issues: [] };
    g.issues.push(i);
    groups.set(i.deal_id, g);
  }
  return [...groups.values()];
}

function checked(r: { open: number; new: number; fixed: number }): string {
  if (!r.open) return "Every open deal is on track";
  if (r.new === 1) return "Checked. One new thing to look at.";
  if (r.new) return `Checked. ${r.new} new things to look at.`;
  return "Checked. Nothing new since last time.";
}

function slippingTitle(n: number): string {
  if (!n) return "Nothing is slipping";
  return n === 1 ? "1 deal is slipping" : `${n} deals are slipping`;
}

function Slipping({ bid, info, onAdd }: { bid: string; info: Overview; onAdd: () => void }) {
  const [shown, setShown] = useState(5);
  const [fixing, setFixing] = useState<{ deal: Deal; fix: Fix } | null>(null);
  const [proposing, setProposing] = useState<Deal | null>(null);
  const found = useApi<{ items: FoundIssue[] }>(spath(bid, "/pipeline/issues"));
  const check = useAction(() => api.post<{ open: number; new: number; fixed: number }>(spath(bid, "/pipeline/check")), {
    invalidate: touched(bid),
    success: checked,
  });
  const close = useCloseDeal(bid);
  const groups = byDeal(found.data?.items ?? []);
  return (
    <Section
      title={found.data ? slippingTitle(groups.length) : "Deals that are slipping"}
      subtitle="Stuck, past the day you expected, with no next step or no value. Looked at every day; the largest first."
      action={
        <Button size="sm" loading={check.isPending} onClick={() => check.mutate()}>
          Check again
        </Button>
      }
      flush
    >
      <Loaded query={found} rows={3}>
        {() =>
          groups.length ? (
            <>
              <ul className="divide-y divide-border border-t border-border">
                {groups.slice(0, shown).map((g) => (
                  <SlippingRow
                    key={g.deal.id}
                    bid={bid}
                    group={g}
                    busy={close.pending}
                    onFix={(fix) => setFixing({ deal: g.deal, fix })}
                    onPropose={() => setProposing(g.deal)}
                    onWon={() => close.won(g.deal)}
                    onLost={() => close.lost(g.deal)}
                  />
                ))}
              </ul>
              {groups.length > shown ? (
                <div className="border-t border-border px-5 py-3 text-center">
                  <Button variant="ghost" size="sm" onClick={() => setShown(shown + 10)}>
                    Show more
                  </Button>
                </div>
              ) : null}
            </>
          ) : (
            <div className="px-5 pb-5 text-sm text-foreground/80">
              {info.open_deals ? (
                <p>Every open deal has a next step, a value and a date that is still ahead.</p>
              ) : (
                <p>
                  You have no open deals.{" "}
                  <button type="button" className="font-medium text-link hover:underline" onClick={onAdd}>
                    Add the first one
                  </button>{" "}
                  and you'll be told here when it needs a push.
                </p>
              )}
            </div>
          )
        }
      </Loaded>
      <FixSheet
        bid={bid}
        info={info}
        deal={fixing?.deal ?? null}
        fix={fixing?.fix ?? null}
        onClose={() => setFixing(null)}
      />
      {proposing ? (
        <WriteProposal bid={bid} info={info} deal={proposing} open onClose={() => setProposing(null)} />
      ) : null}
    </Section>
  );
}

function SlippingRow({
  bid,
  group: { deal, issues },
  busy,
  onFix,
  onPropose,
  onWon,
  onLost,
}: {
  bid: string;
  group: Group;
  busy: boolean;
  onFix: (fix: Fix) => void;
  onPropose: () => void;
  onWon: () => void;
  onLost: () => void;
}) {
  return (
    <li className="px-5 py-4">
      <div className="flex items-baseline justify-between gap-4">
        <div className="min-w-0">
          <Go to={ownRecord(bid, deal.id)} className="text-[15px] break-words">
            {deal.title}
          </Go>
          <p className="mt-0.5 text-[13px] text-muted-foreground">
            {[deal.customer_name ?? "No customer on it yet", deal.stage_label].join(" · ")}
          </p>
        </div>
        <p className="shrink-0 font-semibold tabular">
          {deal.value_minor ? formatMoney(deal.value_minor, deal.currency) : "—"}
        </p>
      </div>
      <ul className="mt-3 space-y-2">
        {issues.map((i) => {
          const how = FIX_FOR[i.kind];
          return (
            <li
              key={i.kind}
              className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-xl bg-muted px-3.5 py-2.5"
            >
              <div className="flex min-w-0 flex-1 basis-56 items-start gap-2.5">
                <CircleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
                <div className="min-w-0">
                  <p className="text-sm font-medium">{i.detail}</p>
                  <p className="text-[13px] text-foreground/80">{adviceFor(i.kind)}</p>
                </div>
              </div>
              {how ? (
                <Button size="sm" onClick={() => onFix(how.fix)}>
                  {how.label}
                </Button>
              ) : null}
            </li>
          );
        })}
      </ul>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" variant="primary" onClick={onPropose}>
          Write a proposal
        </Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={onWon}>
          It's won
        </Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={onLost}>
          Close as lost
        </Button>
      </div>
    </li>
  );
}

/* ------------------------------------------------------------------ every deal */

type Show = "open" | "won" | "lost";

function AllDeals({ bid, info, onAdd }: { bid: string; info: Overview; onAdd: () => void }) {
  const go = useGo();
  const step = useSteps(bid);
  const [show, setShow] = useState<Show>("open");
  const [q, setQ] = useState("");
  const list = useList<Deal>(spath(bid, `/deals?status=${show}&limit=25${q ? `&q=${encodeURIComponent(q)}` : ""}`));
  const last: Column<Deal> =
    show === "open"
      ? {
          header: "Closes",
          cell: (d) =>
            !d.expected_close ? (
              <span className="text-muted-foreground">No date</span>
            ) : d.expected_close < info.today ? (
              <Badge tone="critical">Was due {formatDay(d.expected_close, { year: undefined })}</Badge>
            ) : (
              <span className="whitespace-nowrap">{formatDay(d.expected_close, { year: undefined })}</span>
            ),
        }
      : show === "won"
        ? { header: "Won on", cell: (d) => (d.won_at ? when(d.won_at, info.timezone, false) : "—") }
        : { header: "Why", cell: (d) => d.lost_reason ?? "No reason given" };
  const columns: Column<Deal>[] = [
    {
      header: "Deal",
      cell: (d) => (
        <span className="flex min-w-0 items-center gap-3">
          <Tile name={d.customer_name ?? d.title} />
          <span className="min-w-0">
            <span className="line-clamp-2 font-medium break-words">{d.title}</span>
            <span className="block text-[13px] font-normal text-muted-foreground">
              {d.customer_name ?? "No customer on it yet"}
            </span>
          </span>
        </span>
      ),
    },
    {
      header: "Value",
      align: "right",
      cell: (d) =>
        d.value_minor ? (
          <span className="font-medium">{formatMoney(d.value_minor, d.currency)}</span>
        ) : (
          <span className="text-muted-foreground">Not set</span>
        ),
    },
    ...((show === "open"
      ? [
          {
            header: "Stage",
            cell: (d) => <StepDot tone={step(d.pipeline_id, d.stage_key).tone}>{d.stage_label}</StepDot>,
          },
          {
            header: "Chance",
            wide: true,
            cell: (d) => {
              const { chance, tone } = step(d.pipeline_id, d.stage_key);
              return chance === undefined ? "—" : <Ring share={chance} tone={tone} />;
            },
          },
          {
            header: "Next step",
            cell: (d) => d.next_action ?? <span className="text-muted-foreground">None</span>,
            className: "max-w-56",
          },
        ]
      : [{ header: "Result", cell: (d) => <Pill word={dealWord(d.status)} /> }]) as Column<Deal>[]),
    last,
  ];
  return (
    <Section
      title="All deals"
      subtitle={
        <>
          To drag them from stage to stage, <Go to={boardPath(bid)}>open the board</Go>.
        </>
      }
      action={
        <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={onAdd}>
          New deal
        </Button>
      }
      flush
    >
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-4">
        <Segmented<Show>
          value={show}
          onChange={setShow}
          options={[
            { value: "open", label: "Open" },
            { value: "won", label: "Won" },
            { value: "lost", label: "Lost" },
          ]}
        />
        <SearchBox label="Find a deal or a customer" onSearch={setQ} />
      </div>
      <LoadedList list={list}>
        {(rows) => (
          <DataTable
            label="Deals"
            rows={rows}
            columns={columns}
            rowKey={(d) => d.id}
            onRowClick={(d) => go(ownRecord(bid, d.id))}
            hasMore={list.hasMore}
            onMore={list.more}
            loadingMore={list.loadingMore}
            empty={
              q ? (
                <EmptyState title="No deal matches that" body="Try fewer letters, or look under another heading." />
              ) : show === "open" ? (
                <EmptyState
                  icon={<Handshake className="size-5" aria-hidden />}
                  title="No open deals"
                  body="Add something you hope to sell. You'll see what needs a push, and can send the proposal from it."
                  action={
                    <Button variant="primary" onClick={onAdd}>
                      New deal
                    </Button>
                  }
                />
              ) : (
                <EmptyState
                  title={show === "won" ? "No deals won yet" : "No deals lost"}
                  body="Deals you close show here, and in your results."
                />
              )
            }
          />
        )}
      </LoadedList>
    </Section>
  );
}
