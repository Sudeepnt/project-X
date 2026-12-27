/** Past weeks: one line for each week, whatever was kept from it (the review, the Monday note, the week's list). */
import { History, PenLine } from "lucide-react";
import { type Column, DataTable, Loaded, Section, Stat, Stats } from "@/components/kit";
import { Badge, Button, EmptyState } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime, formatNumber, formatPercent } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { ForecastTable } from "./outlook";
import { Amount, Back, Go, herePath, mistakePath, NotHere, Pill, touched, useGo } from "./parts";
import { aiCost, ScoreTable } from "./score";
import type { Agenda, MondayNote, WeekReview } from "./types";
import { AgendaList } from "./week";
import { partName, severityWord, shown, targetWord, weekName } from "./words";

const REVIEWS = "/brain/reviews?limit=104";
const NOTES = "/strategy/reviews";
const LISTS = "/ceo/agendas?limit=52";

interface Kept {
  week: string;
  written?: string;
  note?: MondayNote;
  list?: Agenda;
}

export function WeeksTab({ bid }: { bid: string }) {
  const go = useGo();
  const reviews = useApi<{ items: { week: string; created_at: string }[] }>(bpath(bid, REVIEWS));
  const notes = useApi<{ items: MondayNote[] }>(bpath(bid, NOTES)).data?.items ?? [];
  const lists = useApi<{ items: Agenda[] }>(bpath(bid, LISTS)).data?.items ?? [];
  const write = useAction(() => api.post<WeekReview>(bpath(bid, "/brain/reviews")), {
    invalidate: touched(bid),
    success: "This week's review is ready",
    onSuccess: (r) => go(herePath(bid, r.week)),
  });
  const button = (
    <Button
      variant="primary"
      icon={<PenLine className="size-4" aria-hidden />}
      loading={write.isPending}
      onClick={() => write.mutate()}
    >
      Write this week's review now
    </Button>
  );
  const columns: Column<Kept>[] = [
    { header: "Week", cell: (k) => weekName(k.week) },
    {
      header: "What was kept",
      cell: (k) => (
        <span className="inline-flex flex-wrap gap-1.5">
          {k.written ? <Badge>Review</Badge> : null}
          {k.note ? <Badge>Monday note</Badge> : null}
          {k.list ? <Badge>The week's list</Badge> : null}
        </span>
      ),
    },
    ...(notes.length
      ? [
          {
            header: "In short",
            wide: true,
            cell: (k: Kept) => <span className="text-foreground/80">{k.note?.summary ?? "—"}</span>,
          },
        ]
      : []),
    { header: "First written", wide: true, cell: (k) => (k.written ? formatDateTime(k.written) : "—") },
  ];
  return (
    <Section
      title="Past weeks"
      subtitle="Every Monday the week is written down as it was. Writing it again now replaces this week's."
      action={button}
      flush
    >
      <Loaded query={reviews} rows={3}>
        {({ items }) => {
          const by = new Map<string, Kept>();
          const at = (week: string) => {
            const k = by.get(week) ?? { week };
            by.set(week, k);
            return k;
          };
          for (const r of items) at(r.week).written = r.created_at;
          for (const n of notes) at(n.week).note = n;
          for (const l of lists) at(l.week).list = l;
          const rows = [...by.values()].sort((a, b) => b.week.localeCompare(a.week));
          return (
            <DataTable
              label="Past weeks"
              rows={rows}
              columns={columns}
              rowKey={(k) => k.week}
              onRowClick={(k) => go(herePath(bid, k.week))}
              empty={
                <EmptyState
                  icon={<History className="size-5" aria-hidden />}
                  title="No week has been written down yet"
                  body="The first one is written next Monday by itself. You can also write this week's now."
                />
              }
            />
          );
        }}
      </Loaded>
    </Section>
  );
}

function mistakesText(i: NonNullable<WeekReview["incidents"]>): string {
  if (!i.count) return "Nothing went wrong this week.";
  const all = i.count === 1 ? "One thing went wrong." : `${formatNumber(i.count)} things went wrong.`;
  const open = i.open === 1 ? "One is still open." : `${formatNumber(i.open)} are still open.`;
  if (!i.rescues) return `${all} ${open}`;
  const saved =
    i.rescues === 1 ? "A person had to finish the work once." : `A person had to finish the work ${i.rescues} times.`;
  return `${all} ${open} ${saved}`;
}

function Review({ bid, r }: { bid: string; r: WeekReview }) {
  const n = r.three_numbers;
  const i = r.inputs;
  const currency = n?.currency ?? undefined;
  const items = r.incidents?.items ?? [];
  const checked = r.forecast_against_actual?.items ?? [];
  const line = (x: (typeof items)[number]) => (
    <li key={x.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 py-3">
      <span className="min-w-0">
        <span className="block text-sm break-words">{x.title}</span>
        <span className="block text-[13px] text-muted-foreground">{partName(x.module)}</span>
      </span>
      {x.status === "closed" ? <Badge tone="good">Closed</Badge> : <Go to={mistakePath(bid, x.id)}>Still open</Go>}
    </li>
  );
  return (
    <>
      <Stats>
        <Stat label="Income, month to date" value={<Amount minor={n?.revenue_minor} currency={currency} />} />
        <Stat
          label="Profit, month to date"
          value={<Amount minor={n?.profit_minor} currency={currency} />}
          tone={(n?.profit_minor ?? 0) < 0 ? "critical" : undefined}
        />
        <Stat
          label="Customers lost"
          value={n?.churn_rate == null ? "—" : shown(n.churn_rate, "share", currency)}
          hint="In the 30 days before"
        />
        <Stat label="Pieces of work finished" value={formatNumber(i?.loops_closed_7d)} hint="In that week" />
      </Stats>
      <Section title="What went wrong" subtitle={r.incidents ? mistakesText(r.incidents) : undefined} flush>
        {items.length ? (
          <>
            <ul className="divide-y divide-border border-t border-border">{items.slice(0, 5).map(line)}</ul>
            {items.length > 5 ? (
              <div className="border-t border-border py-4">
                <details>
                  <summary className="cursor-pointer px-5 text-sm font-medium text-link">
                    Show the other {items.length - 5}
                  </summary>
                  <ul className="mt-3 divide-y divide-border border-t border-border">{items.slice(5).map(line)}</ul>
                </details>
              </div>
            ) : null}
          </>
        ) : null}
      </Section>
      {r.scorecard ? (
        <Section title="How each part did" subtitle="Out of 100, that week." flush>
          <ScoreTable card={r.scorecard} />
        </Section>
      ) : null}
      <Section title="You and the AI" subtitle={i?.compute_rule}>
        <ul className="space-y-1.5 text-sm">
          <li>
            You changed or said no to {formatPercent(i?.founder_override_rate_30d, 0)} of what was put to you in 30
            days.
          </li>
          <li className={i?.compute_within_rule === false ? "text-destructive" : undefined}>
            {i?.compute_within_rule === false
              ? `The AI cost ${aiCost(i?.compute_usd_30d)} in 30 days, over that limit.`
              : `The AI cost ${aiCost(i?.compute_usd_30d)} in 30 days, inside that limit.`}
          </li>
        </ul>
      </Section>
      {checked.length ? (
        <Section title="Forecasts that came due" flush>
          <ForecastTable bid={bid} items={checked} currency={currency} />
        </Section>
      ) : null}
    </>
  );
}

function Note({ note }: { note: MondayNote }) {
  return (
    <Section title="The Monday note" subtitle={note.summary}>
      {note.risks.length ? (
        <ul className="space-y-2 text-sm">
          {note.risks.map((r) => (
            <li key={r.key} className="flex flex-wrap items-center gap-2">
              <Pill word={severityWord(r.severity)} />
              <span className="min-w-0 break-words">{r.message}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {note.objectives.length ? (
        <>
          <p className="mt-4 mb-2 text-[13px] font-medium text-foreground/80">Targets that day</p>
          <ul className="space-y-2 text-sm">
            {note.objectives.map((o) => (
              <li key={o.id} className="flex flex-wrap items-center gap-2">
                <Pill word={targetWord(o.status)} />
                <span className="min-w-0 break-words">{o.title}</span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </Section>
  );
}

export function WeekPage({ bid, week }: { bid: string; week: string }) {
  const review = useApi<WeekReview>(bpath(bid, `/brain/reviews/${week}`));
  const notes = useApi<{ items: MondayNote[] }>(bpath(bid, NOTES));
  const lists = useApi<{ items: Agenda[] }>(bpath(bid, LISTS));
  const note = notes.data?.items.find((x) => x.week === week);
  const list = lists.data?.items.find((x) => x.week === week);
  const none = review.error instanceof ApiError && review.error.status === 404;
  const looked = notes.data && lists.data;
  if (none && looked && !note && !list) return <NotHere bid={bid} />;
  return (
    <div>
      <Back bid={bid} tab="weeks">
        Past weeks
      </Back>
      <h1 className="mb-1 text-[28px] font-semibold leading-tight tracking-[-0.03em]">{weekName(week)}</h1>
      <p className="mb-5 text-sm text-muted-foreground">
        {review.data?.as_of ? `Written on ${formatDateTime(review.data.as_of)}` : "As it was kept that Monday"}
      </p>
      {list?.items.length ? (
        <Section title="What mattered most that week" flush>
          <AgendaList bid={bid} items={list.items} />
        </Section>
      ) : null}
      {note ? <Note note={note} /> : null}
      {none ? null : (
        <Loaded query={review} rows={4}>
          {(r) => <Review bid={bid} r={r} />}
        </Loaded>
      )}
    </div>
  );
}
