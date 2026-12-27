/** Who uses it: how many people, how far they get, and who comes back. For a shop, app or members' area online. */
import { Users } from "lucide-react";
import { useState } from "react";
import { DataTable, Loaded, Section, Stat, Stats } from "@/components/kit";
import { Button, EmptyState } from "@/components/ui";
import { formatDay, formatNumber, formatPercent, sentence } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { websitePath } from "./links";
import type { Usage } from "./types";
import { ConnectSheet, StepsSheet } from "./usage-sheets";
import { Go } from "./words";

export function UsageTab({ bid }: { bid: string }) {
  const [sheet, setSheet] = useState<"connect" | "steps" | null>(null);
  const usage = useApi<Usage>(bpath(bid, "/product/analytics"), { refetchInterval: 60_000 });
  const connect = (primary: boolean) => (
    <Button variant={primary ? "primary" : "secondary"} onClick={() => setSheet("connect")}>
      Connect your app or shop
    </Button>
  );
  return (
    <>
      <Loaded query={usage}>
        {(u) =>
          u.events.length || u.monthly_active ? (
            <Numbers u={u} onSteps={() => setSheet("steps")} connect={connect(false)} />
          ) : (
            <Section title="Who uses it" flush>
              <EmptyState
                icon={<Users className="size-6" aria-hidden />}
                title="No numbers yet"
                body="If customers use something of yours online, such as an app, a shop or a members' area, connect it and see how many people use it, where they stop, and who comes back. If you have nothing like that, you can leave this empty."
                action={connect(true)}
              />
            </Section>
          )
        }
      </Loaded>
      <p className="px-1 text-[13px] text-muted-foreground">
        Visitors to the website we make for you are counted on their own, in <Go to={websitePath(bid)}>Website</Go>.
      </p>
      {sheet === "connect" ? <ConnectSheet bid={bid} onClose={() => setSheet(null)} /> : null}
      {sheet === "steps" && usage.data ? (
        <StepsSheet bid={bid} usage={usage.data} onClose={() => setSheet(null)} />
      ) : null}
    </>
  );
}

function Numbers({ u, onSteps, connect }: { u: Usage; onSteps: () => void; connect: React.ReactNode }) {
  const top = Math.max(1, ...u.funnel.map((s) => s.users));
  return (
    <>
      <Stats className="grid-cols-3 lg:grid-cols-3">
        <Stat label="Used it today" value={formatNumber(u.daily_active)} />
        <Stat label="Last 7 days" value={formatNumber(u.weekly_active)} />
        <Stat label="Last 30 days" value={formatNumber(u.monthly_active)} />
      </Stats>
      <Section
        title="How far people get"
        subtitle="People who did each step and every step before it, in the last 30 days."
        action={<Button onClick={onSteps}>Change the steps</Button>}
      >
        <ol className="space-y-4" aria-label="Steps">
          {u.funnel.map((s, n) => {
            const before = u.funnel[n - 1]?.users;
            return (
              <li key={s.step}>
                <div className="flex flex-wrap items-baseline justify-between gap-x-4 text-sm">
                  <span className="min-w-0 break-words font-medium">{sentence(s.step)}</span>
                  <span className="tabular">
                    {s.users === 1 ? "1 person" : `${formatNumber(s.users)} people`}
                    {before ? (
                      <span className="text-muted-foreground">
                        {" "}
                        · {formatPercent(s.users / before, 0)} of the step before
                      </span>
                    ) : null}
                  </span>
                </div>
                <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-accent" aria-hidden>
                  <div className="h-full rounded-full bg-brand" style={{ width: `${(s.users / top) * 100}%` }} />
                </div>
              </li>
            );
          })}
        </ol>
      </Section>
      <Section
        title="Who comes back"
        subtitle="Of the people who took the first step in a week, how many were still using it in their fourth week."
        flush
      >
        <DataTable
          label="Who comes back"
          rows={u.retention}
          rowKey={(w) => w.week}
          columns={[
            { header: "Week starting", cell: (w) => formatDay(w.week) },
            { header: "Joined", align: "right", cell: (w) => formatNumber(w.joined) },
            {
              header: "Still using it",
              align: "right",
              cell: (w) =>
                w.retention === null
                  ? "Nobody joined"
                  : `${formatNumber(w.active_week_4)} (${formatPercent(w.retention, 0)})`,
            },
          ]}
        />
      </Section>
      <Section
        title="What your app or shop sends"
        subtitle="Each thing it told us people did in the last 30 days."
        action={connect}
        flush
      >
        <DataTable
          label="What your app or shop sends"
          rows={u.events}
          rowKey={(e) => e.name}
          empty={<EmptyState title="Nothing in the last 30 days" body="Check that it is still connected." />}
          columns={[
            { header: "What people did", cell: (e) => <span className="font-medium">{sentence(e.name)}</span> },
            { header: "People", align: "right", cell: (e) => formatNumber(e.users) },
            { header: "Last time", align: "right", cell: (e) => formatDay(e.last_at) },
          ]}
        />
      </Section>
    </>
  );
}
