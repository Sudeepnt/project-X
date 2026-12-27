/** One department: how it is doing, what it did lately, and every skill it has. */
import { Loaded, Section, Stat, Stats } from "@/components/kit";
import { EmptyState, PageHeader } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { sentence, timeAgo } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { ownNumbers } from "./numbers";
import { BackLink, decisionPath, Go, hubPath, Notice, Pill, useWho, WorkLine } from "./parts";
import { waitingText } from "./team";
import type { DepartmentReport, RecentWork, Skill } from "./types";
import { outcomeWord, stageWord, statusWord } from "./words";

/** Where each department's own work is done, for "open its screens". */
const PLACES: Record<string, [area: string, label: string][]> = {
  gtm: [
    ["campaigns", "Campaigns"],
    ["content", "Content"],
    ["sales", "Sales"],
  ],
  finance: [
    ["money", "Getting paid"],
    ["books", "Books"],
  ],
  ops: [["work", "Work and customers"]],
  people: [["people", "People"]],
  legal: [["legal", "Contracts and deadlines"]],
  compliance: [["legal", "Contracts and deadlines"]],
  product: [
    ["website", "Website"],
    ["product", "Product"],
  ],
  strategy: [["strategy", "Strategy"]],
  network: [["village", "Village"]],
};

const howItWasDone = (w: RecentWork): string => {
  if (w.status === "rejected") return "You said no";
  if (w.alone) return "Did it alone and told you";
  return w.changed ? "You changed it first" : "After a yes";
};

export function RecentList({ bid, items }: { bid: string; items: RecentWork[] }) {
  if (!items.length)
    return (
      <EmptyState
        title="Nothing finished yet"
        body="What this department does, or is stopped from doing, shows here."
      />
    );
  return (
    <ul className="divide-y divide-border border-t border-border">
      {items.map((w) => (
        <li key={w.decision_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3">
          <div className="min-w-0 flex-1 basis-56">
            <Go to={decisionPath(bid, w.decision_id)} className="text-sm font-medium break-words hover:underline">
              {w.title}
            </Go>
            <p className="text-[13px] text-muted-foreground">
              {howItWasDone(w)}, {timeAgo(w.at)}
            </p>
          </div>
          <Pill word={outcomeWord(w.status)} />
        </li>
      ))}
    </ul>
  );
}

function SkillRow({ bid, s }: { bid: string; s: Skill }) {
  const { proven, unproven } = s.parts.verifier;
  return (
    <li className="px-5 py-3.5">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <Go to={hubPath(bid, s.key)} className="text-sm font-medium hover:underline">
          {s.title}
        </Go>
        <Pill word={stageWord(s.stage)} />
      </div>
      <p className="mt-1 text-[13px] text-muted-foreground">
        Judged by: {s.graded_by}.{" "}
        {proven > 0 ? `Results on record in 30 days: ${proven}.` : "No result on record in the last 30 days."}
        {unproven > 0 ? ` Said to be done, with no result yet: ${unproven}.` : ""}
      </p>
    </li>
  );
}

export function DepartmentPage({ bid, module }: { bid: string; module: string }) {
  const { currency } = useWho(bid);
  const report = useApi<DepartmentReport>(bpath(bid, `/executives/${encodeURIComponent(module)}`));
  const skills = useApi<{ items: Skill[] }>(bpath(bid, `/packs?module=${encodeURIComponent(module)}`));
  const r = report.data;
  return (
    <div>
      <BackLink to={hubPath(bid)} label="Your AI team" />
      <Loaded query={report} rows={6}>
        {(d) => (
          <>
            <PageHeader
              title={d.name ?? sentence(d.module)}
              subtitle={`${d.executive}, AI`}
              actions={<Pill word={statusWord(d.status)} />}
            />
            {d.why.length ? (
              <Notice tone={d.status === "blocked" ? "critical" : "warning"}>
                <ul className="space-y-1">
                  {d.why.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              </Notice>
            ) : null}
            {d.decisions_waiting.count ? (
              <Notice>
                {waitingText(d.decisions_waiting.count, d.decisions_waiting.oldest_days)}{" "}
                <Go to={`/b/${bid}/decisions`}>Open your decisions</Go>
              </Notice>
            ) : null}
            <Numbers numbers={ownNumbers(d.numbers, currency)} />
            <Section title="What it did" subtitle="The latest work, and what became of it" flush>
              <div className="px-5 pb-3">
                <WorkLine work={d.work ?? { done: 0, changed: 0, turned_down: 0, undone: 0, failed: 0 }} />
                <p className="mt-0.5 text-xs text-muted-foreground">Counted over the last {d.work_days} days.</p>
              </div>
              <RecentList bid={bid} items={d.recent} />
            </Section>
            {d.briefing.length ? (
              <Section title="What it wants you to know">
                <ul className="space-y-3">
                  {d.briefing.map((b) => (
                    <li key={`${b.kind}${b.title}`}>
                      <p className="text-sm font-medium">{b.title}</p>
                      <p className="text-sm text-foreground/80">{b.body}</p>
                    </li>
                  ))}
                </ul>
              </Section>
            ) : null}
          </>
        )}
      </Loaded>
      {r ? (
        <Section title="What it can do" subtitle="Open a skill to see how the work is done and change it" flush>
          <Loaded query={skills} rows={4}>
            {({ items }) =>
              items.length ? (
                <ul className="divide-y divide-border border-t border-border">
                  {items.map((s) => (
                    <SkillRow key={s.key} bid={bid} s={s} />
                  ))}
                </ul>
              ) : (
                <EmptyState title="No skills yet" />
              )
            }
          </Loaded>
        </Section>
      ) : null}
      {PLACES[module] && r ? (
        <p className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted-foreground">
          Where its work is:
          {PLACES[module].map(([area, label]) => (
            <Go key={area} to={areaPath(bid, area)}>
              {label}
            </Go>
          ))}
        </p>
      ) : null}
    </div>
  );
}

function Numbers({ numbers }: { numbers: { label: string; value: string }[] }) {
  if (!numbers.length) return null;
  return (
    <Stats>
      {numbers.slice(0, 8).map((n) => (
        <Stat key={n.label} label={n.label} value={n.value} />
      ))}
    </Stats>
  );
}
