/** Plan and progress: what the business aims for, what could go wrong, how it is going, and what to tell the board. */
import { useEffect } from "react";
import { HubPage, Loaded, Stat, Stats } from "@/components/kit";
import { useParams } from "@/lib/nav";
import { bpath, useApi, useBid } from "@/lib/queries";
import { BoardTab, PackPage } from "./board";
import { IdeaPage, IdeasTab } from "./ideas";
import { hub } from "./meta";
import { OutlookTab } from "./outlook";
import { Amount, hubPath, NotHere, useGo } from "./parts";
import { RisksTab } from "./risks";
import { ScoreTab } from "./score";
import { TargetsTab } from "./targets";
import type { Overview } from "./types";
import { WeekTab } from "./week";
import { WeekPage, WeeksTab } from "./weeks";
import { isWeek, shown } from "./words";

const num = (v: unknown): number | null => (typeof v === "number" ? v : null);

function reachedText(done: number, all: number): string {
  if (!all) return "None set";
  return `${done} of ${all}`;
}

function Top({ bid }: { bid: string }) {
  const o = useApi<Overview>(bpath(bid, "/strategy/overview")).data;
  const money = o?.numbers.finance;
  const currency = typeof money?.currency === "string" ? money.currency : undefined;
  const income = num(money?.revenue_mtd_minor);
  const profit = num(money?.net_mtd_minor);
  const churn = num((o?.numbers.gtm?.churn as { rate?: unknown } | undefined)?.rate);
  const running = o?.objectives ?? [];
  return (
    <Stats>
      <Stat label="Income this month" value={<Amount minor={income} currency={currency} />} />
      <Stat
        label="Profit this month"
        value={<Amount minor={profit} currency={currency} />}
        tone={profit != null && profit < 0 ? "critical" : undefined}
        hint={profit != null && profit < 0 ? "You spent more than came in" : undefined}
      />
      <Stat
        label="Customers lost"
        value={churn == null ? "—" : shown(churn, "share", currency)}
        hint="In the last 30 days"
      />
      <Stat
        label="Targets reached"
        value={o ? reachedText(running.filter((t) => t.would_be === "met").length, running.length) : "—"}
        hint={o && running.length ? "Of the ones running now" : undefined}
      />
    </Stats>
  );
}

function Hub({ bid }: { bid: string }) {
  const waiting = useApi<{ items: { waiting?: boolean }[] }>(bpath(bid, "/strategy/board-packs")).data?.items;
  const views: Record<string, () => React.ReactNode> = {
    week: () => <WeekTab bid={bid} />,
    targets: () => <TargetsTab bid={bid} />,
    risks: () => <RisksTab bid={bid} />,
    score: () => <ScoreTab bid={bid} />,
    outlook: () => <OutlookTab bid={bid} />,
    weeks: () => <WeeksTab bid={bid} />,
    ideas: () => <IdeasTab bid={bid} />,
    board: () => <BoardTab bid={bid} />,
  };
  return (
    <HubPage
      title={hub.title}
      subtitle="What you aim for, what could go wrong, and how each part of the business is doing."
      tabs={hub.tabs.map((t) => ({
        id: t.id,
        label: t.label,
        count: t.id === "board" ? waiting?.filter((p) => p.waiting).length : undefined,
        render: views[t.id] ?? (() => null),
      }))}
    >
      <Top bid={bid} />
    </HubPage>
  );
}

function ToTab({ to }: { to: string }) {
  const go = useGo();
  // biome-ignore lint/correctness/useExhaustiveDependencies: go once, when the place is known
  useEffect(() => {
    go(to, true);
  }, [to]);
  return null;
}

/** A link carries only an id. Ask the server what it is, then show that thing. */
function RecordPage({ bid, id }: { bid: string; id: string }) {
  const found = useApi<{ id: string; kind: string }>(bpath(bid, `/strategy/lookup/${id}`));
  if (found.error) return <NotHere bid={bid} />;
  return (
    <Loaded query={found}>
      {(f) => {
        if (f.kind === "demand_check") return <IdeaPage bid={bid} id={f.id} />;
        if (f.kind === "board_pack") return <PackPage bid={bid} id={f.id} />;
        return <ToTab to={`${hubPath(bid, f.kind === "objective" ? "targets" : "risks")}&open=${f.id}`} />;
      }}
    </Loaded>
  );
}

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  if (!id) return <Hub bid={bid} />;
  return isWeek(id) ? <WeekPage bid={bid} week={id} /> : <RecordPage bid={bid} id={id} />;
}
