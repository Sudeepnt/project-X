/** Who works for you: one card per department, the ones that need a look first. */
import { ChevronRight, UsersRound } from "lucide-react";
import { Loaded } from "@/components/kit";
import { Card, EmptyState } from "@/components/ui";
import { formatNumber, sentence } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { ownNumbers } from "./numbers";
import { Go, hubPath, Pill, useWho, WorkLine } from "./parts";
import type { Report } from "./types";
import { statusWord } from "./words";

const FIRST: Record<string, number> = { blocked: 0, needs_attention: 1 };
export const waitingText = (count: number, days: number): string => {
  const what = count === 1 ? "1 decision waits for your yes" : `${formatNumber(count)} decisions wait for your yes`;
  return days > 0 ? `${what}, the oldest for ${days === 1 ? "1 day" : `${formatNumber(days)} days`}.` : `${what}.`;
};

function DepartmentCard({ bid, r, currency }: { bid: string; r: Report; currency?: string }) {
  const numbers = ownNumbers(r.numbers, currency).slice(0, 3);
  const { count, oldest_days } = r.decisions_waiting;
  const says = r.why.slice(0, 2);
  if (count > 0 && !says.some((w) => w.includes("decision"))) says.push(waitingText(count, oldest_days));
  if (!says.length) says.push("Nothing needs you here.");
  return (
    <Card className="flex flex-col p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-[17px] font-semibold tracking-[-0.02em]">
            <Go to={hubPath(bid, r.module)} className="hover:underline underline-offset-4">
              {r.name ?? sentence(r.module)}
            </Go>
          </h2>
          <p className="text-[13px] text-muted-foreground">{r.executive}, AI</p>
        </div>
        <Pill word={statusWord(r.status)} />
      </div>
      <ul className="mt-3 space-y-1 text-sm text-foreground/80">
        {says.map((w) => (
          <li key={w}>{w}</li>
        ))}
      </ul>
      {numbers.length ? (
        <dl className="mt-3 flex flex-wrap gap-x-5 gap-y-2">
          {numbers.map((n) => (
            <div key={n.label}>
              <dt className="text-xs text-muted-foreground">{n.label}</dt>
              <dd className="text-sm font-semibold tabular">{n.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      <div className="mt-auto pt-4">
        <p className="text-xs text-muted-foreground">In the last 30 days</p>
        {r.work ? <WorkLine work={r.work} /> : null}
        <Go
          to={hubPath(bid, r.module)}
          className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-link hover:underline"
        >
          {r.owns_packs.length === 1 ? "See its skill" : `See its ${r.owns_packs.length} skills`}
          <ChevronRight className="size-4 rtl:rotate-180" aria-hidden />
        </Go>
      </div>
    </Card>
  );
}

export function TeamTab({ bid }: { bid: string }) {
  const { currency } = useWho(bid);
  const team = useApi<{ items: Report[] }>(bpath(bid, "/executives"));
  return (
    <Loaded query={team} rows={6}>
      {({ items }) => {
        const shown = items
          .filter((r) => r.owns_packs.length)
          .sort((a, b) => (FIRST[a.status] ?? 2) - (FIRST[b.status] ?? 2));
        if (!shown.length) return <EmptyState icon={<UsersRound className="size-5" />} title="Nobody works here yet" />;
        return (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {shown.map((r) => (
              <DepartmentCard key={r.module} bid={bid} r={r} currency={currency} />
            ))}
          </div>
        );
      }}
    </Loaded>
  );
}
