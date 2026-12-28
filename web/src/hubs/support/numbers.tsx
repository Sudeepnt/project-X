/** How support is going: how fast, how happy, what it is about, and week by week. */
import { Bars, LineChart } from "@/components/charts";
import { Section, Stat, Stats } from "@/components/kit";
import { EmptyState, Skeleton } from "@/components/ui";
import { formatDay, formatNumber, formatWait } from "@/lib/format";
import type { Numbers } from "./types";
import { byWord, channelWord, kindWord } from "./words";

export function NumbersTab({ n }: { bid: string; n: Numbers | undefined }) {
  if (!n) return <Skeleton className="h-64" />;
  if (!n.came_in && !n.weeks.some((w) => w.came_in || w.solved))
    return (
      <EmptyState
        title="Nothing to count yet"
        body="Once customers ask things, you see here how fast they get an answer and what they ask about."
      />
    );
  const list = (rows: { key: string; count: number }[], word: (k: string) => string) =>
    [...rows].sort((a, b) => b.count - a.count).map((r) => ({ label: word(r.key), value: r.count }));
  return (
    <>
      <Section title="Week by week" subtitle="Questions that came in, and questions solved.">
        <LineChart
          labels={n.weeks.map((w) => w.week)}
          formatLabel={(w) => formatDay(w, { year: undefined })}
          series={[
            { key: "in", label: "Came in", values: n.weeks.map((w) => w.came_in), color: "var(--chart-1)" },
            { key: "solved", label: "Solved", values: n.weeks.map((w) => w.solved), color: "var(--chart-2)" },
          ]}
        />
      </Section>
      <Stats className="lg:grid-cols-3">
        <Stat label={`Came in, last ${n.days} days`} value={formatNumber(n.came_in)} />
        <Stat label="Of those, solved" value={formatNumber(n.solved)} />
        <Stat
          label="Usual time to solve"
          value={n.solve_hours == null ? "—" : n.solve_hours ? formatWait(n.solve_hours * 60) : "Under an hour"}
        />
      </Stats>
      <div className="grid gap-x-4 md:grid-cols-3">
        <Section title="What they ask about">
          <Bars rows={list(n.about, kindWord)} />
        </Section>
        <Section title="Where it comes from">
          <Bars rows={list(n.came_by, channelWord)} />
        </Section>
        <Section title="Who answered">
          {n.answered_by.length ? (
            <Bars rows={list(n.answered_by, byWord)} />
          ) : (
            <p className="text-sm text-muted-foreground">No answers in the last {n.days} days.</p>
          )}
        </Section>
      </div>
    </>
  );
}
