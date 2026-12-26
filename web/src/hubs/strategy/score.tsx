/** How each part of the business is doing, by plain arithmetic, and whether something has changed lately. */
import { Gauge, RefreshCw } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { type Column, DataTable, Loaded, Section, Stat, Stats } from "@/components/kit";
import { Badge, Button, EmptyState, Segmented } from "@/components/ui";
import { api } from "@/lib/api";
import { formatCompact, formatDate, formatMoney, formatNumber, formatPercent, sentence } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Careful } from "./careful";
import { More, touched } from "./parts";
import type { Conditions, ModuleScore, Scorecard, Signal } from "./types";
import { outOf100, partName } from "./words";

const hundred = (n: number) => String(Math.round(n * 100));

/** What is worth knowing about a part of the business beside its score. */
function remarks(m: ModuleScore): string[] {
  const out: string[] = [];
  if (m.still_recovering && m.failures < 0.95) out.push("Still getting over a mistake");
  if (m.still_adapting) out.push("Still getting used to a change");
  if (m.recovery_days != null && !m.still_recovering)
    out.push(
      m.recovery_days === 1
        ? "Back to normal a day after a mistake"
        : `Back to normal ${m.recovery_days} days after a mistake`,
    );
  return out;
}

/** The score week by week, always drawn against 0 to 100, so a small dip looks small. */
function WeekLine({ scores }: { scores: number[] }) {
  const last = Math.max(1, scores.length - 1);
  const points = scores.map((v, i) => `${(i / last) * 94 + 3},${23 - v * 20}`).join(" ");
  const from = Math.round((scores[0] ?? 0) * 100);
  const to = Math.round((scores[scores.length - 1] ?? 0) * 100);
  return (
    <svg
      viewBox="0 0 100 26"
      className="h-6 w-24 text-accent"
      role="img"
      aria-label={`From ${from} to ${to} out of 100`}
    >
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
    </svg>
  );
}

export function ScoreTable({ card, trend }: { card: Scorecard; trend?: boolean }) {
  const columns: Column<ModuleScore>[] = [
    {
      header: "Part of the business",
      cell: (m) => (
        <span>
          {partName(m.module)}
          {remarks(m).map((r) => (
            <span key={r} className="block text-[13px] font-normal text-muted">
              {r}
            </span>
          ))}
        </span>
      ),
    },
    {
      header: "Score",
      align: "right",
      cell: (m) => (
        <span
          className={
            m.score < 0.7
              ? "font-semibold text-critical"
              : m.score < 0.9
                ? "font-semibold text-warning"
                : "font-semibold"
          }
        >
          {hundred(m.score)}
        </span>
      ),
    },
    { header: "Nothing went wrong", align: "right", cell: (m) => hundred(m.failures) },
    { header: "Work got finished", align: "right", cell: (m) => hundred(m.throughput) },
    { header: "AI within budget", align: "right", cell: (m) => hundred(m.money) },
    { header: "Pieces of work", align: "right", cell: (m) => formatNumber(m.actions) },
  ];
  if (trend && card.modules.some((m) => (m.weeks?.length ?? 0) > 1))
    columns.push({
      header: "Week by week",
      wide: true,
      cell: (m) =>
        (m.weeks?.length ?? 0) > 1 ? (
          <span className="block w-24">
            <WeekLine scores={[...(m.weeks ?? [])].reverse().map((w) => w.score)} />
          </span>
        ) : (
          <span className="text-muted">One week so far</span>
        ),
    });
  return (
    <DataTable
      label="Score of each part of the business"
      rows={card.modules}
      columns={columns}
      rowKey={(m) => m.module}
      empty={
        <EmptyState
          icon={<Gauge className="size-5" aria-hidden />}
          title="Nothing to score yet"
          body="Once work gets done in a part of the business, it is scored here every week."
        />
      }
    />
  );
}

/** AI cost arrives in US dollars, whatever the business's own currency is. */
export const aiCost = (usd: number | null | undefined) =>
  usd == null ? "—" : formatMoney(Math.round(usd * 100), "USD");

function signalText(s: Signal): string {
  if (s.status === "thin" || s.recent == null || s.usual == null)
    return "Not enough history yet. This needs about two months of records.";
  const recent = formatCompact(s.recent);
  const usual = formatCompact(s.usual);
  if (s.status === "shifted")
    return s.since
      ? `${recent} lately against a usual ${usual}, since ${formatDate(s.since)}`
      : `${recent} lately against a usual ${usual}`;
  return `${recent} lately, ${usual} as a rule`;
}
const SIGNAL: Record<string, { label: string; tone: "neutral" | "good" | "critical" }> = {
  normal: { label: "As usual", tone: "good" },
  shifted: { label: "Changed", tone: "critical" },
  thin: { label: "Too early to say", tone: "neutral" },
};

function Changed({ bid }: { bid: string }) {
  const now = useApi<Conditions>(bpath(bid, "/brain/conditions"));
  const check = useAction(
    () => api.post<{ new_shifts?: Record<string, string[]> }>(bpath(bid, "/brain/conditions/check")),
    {
      invalidate: touched(bid),
      onSuccess: (r) => {
        const parts = Object.keys(r.new_shifts ?? {}).map(partName);
        if (parts.length) toast.warning(`Something changed: ${parts.join(", ")}`);
        else toast.success("Checked. Nothing new has changed.");
      },
    },
  );
  const button = (
    <Button
      size="sm"
      icon={<RefreshCw className="size-4" aria-hidden />}
      loading={check.isPending}
      onClick={() => check.mutate()}
    >
      Check now
    </Button>
  );
  return (
    <Section
      title="Has anything changed?"
      subtitle="The last two weeks beside the three months before, looked at once a day. When something moves, the AI asks first there."
      action={button}
      flush
    >
      <Loaded query={now} rows={2}>
        {(c) =>
          c.signals.length ? (
            <ul className="divide-y divide-hairline border-t border-hairline">
              {c.signals.map((s) => {
                const w = SIGNAL[s.status] ?? { label: sentence(s.status), tone: "neutral" as const };
                return (
                  <li key={s.key} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 py-3">
                    <div className="min-w-0">
                      <p className="text-[14px] font-medium">{s.label ?? sentence(s.key)}</p>
                      <p className="text-[13px] text-muted">{signalText(s)}</p>
                    </div>
                    <Badge tone={w.tone}>{w.label}</Badge>
                  </li>
                );
              })}
            </ul>
          ) : (
            <EmptyState title="Not checked yet" body="It is looked at once a day. You can also check right now." />
          )
        }
      </Loaded>
    </Section>
  );
}

export function ScoreTab({ bid }: { bid: string }) {
  const [weeks, setWeeks] = useState("4");
  const card = useApi<Scorecard>(bpath(bid, `/brain/scorecard?weeks=${weeks}`));
  return (
    <>
      <Careful bid={bid} here />
      <Loaded query={card} rows={3}>
        {(c) => (
          <>
            <Stats className="sm:grid-cols-3 lg:grid-cols-3">
              <Stat label="All together" value={outOf100(c.overall.score)} hint="This week" />
              <Stat
                label="You changed or said no to"
                value={formatPercent(c.overall.override_rate, 0)}
                hint="Of what was put to you this week"
              />
              <Stat label="AI cost this week" value={aiCost(c.overall.cost_usd_this_week)} />
            </Stats>
            <Section
              title="How each part is doing"
              subtitle="Out of 100, this week. Counted from the records; nobody's opinion."
              action={
                <Segmented
                  size="sm"
                  value={weeks}
                  onChange={setWeeks}
                  options={[
                    { value: "4", label: "4 weeks" },
                    { value: "12", label: "12 weeks" },
                    { value: "26", label: "Half a year" },
                  ]}
                />
              }
              flush
            >
              <ScoreTable card={c} trend />
              <div className="border-t border-hairline px-5 py-4">
                <More label="How the score is made">
                  <p className="max-w-2xl text-[14px] text-text-2">
                    Half of it is whether anything went wrong: work that failed, was undone or missed its date. A
                    quarter is whether work got finished and not left waiting. A quarter is whether the AI stayed within
                    its budget. A mistake you wrote down yourself does not lower it; it stays on the week's list until
                    it is closed.
                  </p>
                </More>
              </div>
            </Section>
          </>
        )}
      </Loaded>
      <Changed bid={bid} />
    </>
  );
}
