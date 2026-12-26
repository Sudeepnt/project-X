/**
 * The cockpit: the one screen a founder runs the business from. The few numbers, what waits for a yes,
 * what each department did and needs, the simulation's opinion, and one box to ask for anything.
 * Everything else is one step away (the menu's "Everything", search, and the links on these cards).
 */
import { CheckCircle2 } from "lucide-react";
import { useState } from "react";
import { Sparkline } from "@/components/charts";
import { DecisionList } from "@/components/decision";
import { fromMinor, toMinor } from "@/components/kit";
import { Button, Card, CardHeader, EmptyState } from "@/components/ui";
import { formatDate, formatMoney, formatNumber, formatPercent, sentence } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, gpath, useApi, useBid } from "@/lib/queries";
import type { Goal } from "@/lib/types";
import { LoadError, Loading } from "@/pages/system";
import { AskBox } from "./AskBox";
import { Departments } from "./Departments";
import { GoalSummary, NoGoal } from "./Goal";
import { target } from "./go";
import { Opinions } from "./Opinions";
import { PartHome } from "./PartHome";
import { areasOfDepartment, departmentPlace } from "./places";
import { Setup } from "./Setup";
import type { Agenda, CockpitData } from "./types";
import { Briefing, ComingUp, ThisWeek } from "./Week";

interface Overview {
  series: { revenue_minor: number }[];
}

function greeting(): string {
  const h = new Date().getHours();
  return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

function Tile({ label, value, hint, spark }: { label: string; value: string; hint?: string; spark?: number[] }) {
  return (
    <div className="flex h-full flex-col rounded-[18px] bg-surface p-4 shadow-[var(--shadow-sm)] ring-1 ring-hairline sm:p-5">
      <span className="text-[13px] text-muted">{label}</span>
      <span className="mt-1.5 text-[22px] font-semibold leading-none tracking-[-0.03em] tabular sm:text-[28px]">
        {value}
      </span>
      {hint ? <span className="mt-2 text-[12.5px] text-muted">{hint}</span> : null}
      {spark && spark.length > 1 ? (
        <div className="mt-auto pt-3">
          <Sparkline values={spark} />
        </div>
      ) : null}
    </div>
  );
}

/** The few numbers that matter, in whole units. Each opens the area that explains it. */
function Numbers({ bid, c }: { bid: string; c: CockpitData }) {
  const overview = useApi<Overview>(gpath(bid, "/analytics/overview?days=30"));
  const series = overview.data?.series ?? [];
  const three = c.three_numbers ?? {};
  const currency = three.currency ?? c.business.currency;
  // A headline figure reads better without the small change: round to the whole unit of the currency.
  const money = (v: number | null) => {
    if (v === null) return formatMoney(null, currency);
    const whole = toMinor(String(Math.round(Number(fromMinor(Math.abs(v), currency)))), currency) ?? Math.abs(v);
    return formatMoney(Math.sign(v) * whole, currency, { compact: Math.abs(v) >= 1e11 });
  };
  const customers = num(c.numbers.customers);
  const cash = num(c.numbers.cash_minor);
  const profit = num(three.profit_minor);
  const reports = departmentPlace(bid, "finance", ["reports", "profit", "overview"], "analytics");
  const bank = departmentPlace(bid, "finance", ["bank", "cash"], "analytics");
  const customersPlace = areasOfDepartment("gtm").some((a) => a.id === "sales")
    ? departmentPlace(bid, "gtm", ["customers", "health", "people"], "audience")
    : `/b/${bid}/audience`;
  const tiles = [
    {
      key: "revenue",
      to: reports,
      tile: <Tile label="Revenue" value={money(num(three.revenue_minor))} spark={series.map((s) => s.revenue_minor)} />,
    },
    {
      key: "profit",
      to: reports,
      tile: (
        <Tile
          label="Profit"
          value={money(profit)}
          hint={profit !== null && profit < 0 ? "More went out than came in" : undefined}
        />
      ),
    },
    {
      key: "churn",
      to: customersPlace,
      tile: (
        <Tile
          label="Customers leaving"
          value={customers ? formatPercent(num(three.churn_rate), 1) : "—"}
          hint={
            customers
              ? customers === 1
                ? "Of 1 customer"
                : `Of ${formatNumber(customers)} customers`
              : "No customers on record yet"
          }
        />
      ),
    },
    cash !== null
      ? { key: "cash", to: bank, tile: <Tile label="Cash in the bank" value={money(cash)} /> }
      : { key: "customers", to: customersPlace, tile: <Tile label="Customers" value={formatNumber(customers ?? 0)} /> },
  ];
  return (
    <section aria-label="Key numbers" className="mb-6">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {tiles.map((t) => (
          <Link
            key={t.key}
            {...(target(t.to) as { to: string })}
            className="block min-w-0 rounded-[18px] transition-shadow hover:shadow-[var(--shadow-md)]"
          >
            {t.tile}
          </Link>
        ))}
      </div>
      {three.period ? <p className="mt-2 px-1 text-[12.5px] text-muted">{sentence(three.period)}</p> : null}
    </section>
  );
}

export function Waiting({ bid, c }: { bid: string; c: CockpitData }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Card>
      <CardHeader
        title="Waiting for you"
        subtitle="Approve, edit or decline. Each answer teaches the system."
        action={
          c.decisions.count > 5 ? (
            <Link to={`/b/${bid}/decisions` as string} className="shrink-0">
              <Button size="sm" variant="ghost">
                See all {formatNumber(c.decisions.count)}
              </Button>
            </Link>
          ) : null
        }
      />
      {c.decisions.items.length ? (
        <div className="pb-2">
          <DecisionList bid={bid} items={c.decisions.items.slice(0, 5)} openId={open} onToggle={setOpen} />
        </div>
      ) : (
        <EmptyState
          icon={<CheckCircle2 className="size-6" />}
          title="All clear"
          body="When something needs your judgement, it lands here first."
        />
      )}
    </Card>
  );
}

export function Cockpit() {
  const bid = useBid();
  const cockpit = useApi<CockpitData>(bpath(bid, "/cockpit"), { refetchInterval: 60_000 });
  const c = cockpit.data;
  // A refresh that fails keeps what was on screen; only a first load that fails shows the error.
  if (!c)
    return cockpit.error ? <LoadError error={cockpit.error} retry={() => cockpit.refetch()} /> : <Loading rows={4} />;
  return c.areas?.length ? <PartHome bid={bid} c={c} /> : <WholeHome bid={bid} c={c} />;
}

/** The day, a greeting, and how much waits. */
export function Hello({ c }: { c: CockpitData }) {
  return (
    <header className="mb-5">
      <p className="text-[14px] text-muted">
        {formatDate(new Date().toISOString(), { weekday: "long", day: "numeric", month: "long" })}
      </p>
      <h1 className="mt-0.5 text-[28px] font-bold leading-tight tracking-[-0.03em] sm:text-[32px]">
        {greeting()}, {c.user.name.split(" ")[0]}.
      </h1>
      <p className="mt-1 text-[15px] text-muted">
        {c.decisions.count === 0
          ? "Nothing needs you right now. Everything is running."
          : c.decisions.count === 1
            ? "1 thing needs your call. Everything else is running."
            : `${formatNumber(c.decisions.count)} things need your call. Everything else is running.`}
      </p>
    </header>
  );
}

function WholeHome({ bid, c }: { bid: string; c: CockpitData }) {
  const agenda = useApi<Agenda>(bpath(bid, "/ceo/agenda"));
  const goals = useApi<{ active: Goal | null }>(gpath(bid, "/goals"));
  const [draft, setDraft] = useState<{ text: string; n: number }>();

  return (
    <div>
      <Hello c={c} />
      <AskBox bid={bid} draft={draft} className="mb-6" />
      <Numbers bid={bid} c={c} />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0 space-y-6">
          <Waiting bid={bid} c={c} />
          <Opinions
            bid={bid}
            onAsk={(text) => {
              setDraft({ text, n: Date.now() });
              window.scrollTo({ top: 0, behavior: "smooth" });
            }}
          />
          <Departments bid={bid} />
        </div>
        <div className="min-w-0 space-y-6">
          <Setup bid={bid} />
          {goals.data?.active ? (
            <GoalSummary goal={goals.data.active} bid={bid} />
          ) : goals.data ? (
            <NoGoal bid={bid} />
          ) : null}
          <ThisWeek bid={bid} agenda={agenda.error ? { items: [] } : agenda.data} />
          <ComingUp bid={bid} currency={c.business.currency} />
          <Briefing bid={bid} items={c.briefing} />
        </div>
      </div>
    </div>
  );
}
