/**
 * The cockpit: the one screen a founder runs the business from. The few numbers, what waits for a yes,
 * what each department did and needs, the simulation's opinion, and one box to ask for anything.
 * Everything else is one step away (the menu's "Everything", search, and the links on these cards).
 */
import {
  ChartNoAxesColumn,
  CheckCircle2,
  ChevronRight,
  HeartHandshake,
  Landmark,
  LifeBuoy,
  TrendingUp,
  Users,
  UsersRound,
} from "lucide-react";
import { type ComponentProps, useState } from "react";
import { NumberCard } from "@/components/charts";
import { DecisionList } from "@/components/decision";
import { fromMinor, toMinor } from "@/components/kit";
import { TEAM } from "@/components/review";
import { Button, Card, CardHeader, EmptyState } from "@/components/ui";
import { areaById, areaPath } from "@/hubs/registry";
import { formatDate, formatMoney, formatNumber, formatPercent, sentence } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, gpath, useApi, useBid, useMe } from "@/lib/queries";
import type { Goal } from "@/lib/types";
import { LoadError, Loading } from "@/pages/system";
import { SimOpinions } from "@/sim";
import { AskBox } from "./AskBox";
import { Departments } from "./Departments";
import { GoalSummary } from "./Goal";
import { target } from "./go";
import { PartHome } from "./PartHome";
import { areasOfDepartment, departmentPlace } from "./places";
import { Setup } from "./Setup";
import type { Agenda, CockpitData } from "./types";
import { Briefing, ComingUp, ThisWeek } from "./Week";

function greeting(): string {
  const h = new Date().getHours();
  return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** The few numbers that matter, in whole units. Each opens the area that explains it. */
function Numbers({ bid, c }: { bid: string; c: CockpitData }) {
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
  const period = three.period ? sentence(String(three.period).split(";")[0] ?? "") : "This month";
  const tiles: { to: string; card: ComponentProps<typeof NumberCard> }[] = [
    {
      to: reports,
      card: {
        label: "Revenue",
        value: money(num(three.revenue_minor)),
        icon: <TrendingUp />,
        foot: period,
      },
    },
    {
      to: reports,
      card: {
        label: "Profit",
        value: money(profit),
        icon: <ChartNoAxesColumn />,
        foot: profit !== null && profit < 0 ? "More went out than came in" : period,
      },
    },
    {
      to: customersPlace,
      card: {
        label: "Customers leaving",
        value: customers ? formatPercent(num(three.churn_rate), 1) : "—",
        icon: <HeartHandshake />,
        foot: customers
          ? customers === 1
            ? "Of 1, in 30 days"
            : `Of ${formatNumber(customers)}, in 30 days`
          : "No customers on record yet",
      },
    },
    cash !== null
      ? { to: bank, card: { label: "Cash in the bank", value: money(cash), icon: <Landmark />, foot: "Today" } }
      : {
          to: customersPlace,
          card: { label: "Customers", value: formatNumber(customers ?? 0), icon: <Users />, foot: "Today" },
        },
  ];
  return (
    <section aria-label="Key numbers" className="mb-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {tiles.map((t) => (
          <Link key={t.card.label} {...(target(t.to) as { to: string })} className="block min-w-0 rounded-[14px]">
            <NumberCard {...t.card} leads />
          </Link>
        ))}
      </div>
    </section>
  );
}

/** Customers whose question nobody has answered yet. Says nothing when there are none. */
function Customers({ bid }: { bid: string }) {
  const { data } = useApi<{ counts: { open: number; late: number } }>(bpath(bid, "/ops/tickets?status=open&limit=1"), {
    refetchInterval: 60_000,
  });
  const n = data?.counts;
  if (!n?.open || !areaById("support")) return null;
  return (
    <Link
      to={areaPath(bid, "support") as string}
      className="flex items-center gap-2 px-5 py-3 text-[13px] text-foreground/80 hairline-t hover:text-link"
    >
      <LifeBuoy aria-hidden className="size-4 shrink-0 text-brand" />
      <span>
        {n.open === 1 ? "1 customer waits for an answer" : `${formatNumber(n.open)} customers wait for an answer`}
        {n.late ? <span className="font-medium text-destructive">, {formatNumber(n.late)} too long</span> : null}
      </span>
      <ChevronRight aria-hidden className="ms-auto size-4 text-muted-foreground rtl:rotate-180" />
    </Link>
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
      {c.decisions.with_projectx ? (
        <Link
          to={`/b/${bid}/decisions` as string}
          search={{ show: "projectx" } as never}
          className="flex items-center gap-2 px-5 py-3 text-[13px] text-foreground/80 hairline-t hover:text-link"
        >
          <UsersRound aria-hidden className="size-4 shrink-0 text-brand" />
          {c.decisions.with_projectx === 1
            ? `1 is with the ${TEAM}`
            : `${formatNumber(c.decisions.with_projectx)} are with the ${TEAM}`}
          <ChevronRight aria-hidden className="ms-auto size-4 text-muted-foreground rtl:rotate-180" />
        </Link>
      ) : null}
      {/* Someone let into one part sees their own areas instead: this may not be theirs. */}
      {c.areas?.length ? null : <Customers bid={bid} />}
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
  const bid = useBid();
  // Someone who may only look has nothing to decide.
  const looking = useMe().data?.businesses.find((b) => b.id === bid)?.role === "viewer";
  return (
    <header className="mb-5">
      <p className="eyebrow text-muted-foreground">
        {formatDate(new Date().toISOString(), { weekday: "long", day: "numeric", month: "long" })}
      </p>
      <h1 className="mt-1 font-display text-[30px] leading-[1.15] font-medium tracking-[-0.02em] sm:text-[34px]">
        {greeting()}, {c.user.name.split(" ")[0]}.
      </h1>
      <p className="mt-1.5 text-sm text-muted-foreground">
        {c.decisions.count === 0
          ? "Nothing needs you right now. Everything is running."
          : looking
            ? `${c.decisions.count === 1 ? "1 thing waits" : `${formatNumber(c.decisions.count)} things wait`} for a yes from the team.`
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

  return (
    <div>
      <Hello c={c} />
      <AskBox bid={bid} className="mb-6" />
      <Numbers bid={bid} c={c} />

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0 space-y-4">
          <Setup bid={bid} />
          <Waiting bid={bid} c={c} />
          <Departments bid={bid} />
          <SimOpinions bid={bid} />
        </div>
        <div className="min-w-0 space-y-4">
          {goals.data?.active ? <GoalSummary goal={goals.data.active} bid={bid} /> : null}
          <ThisWeek bid={bid} agenda={agenda.error ? { items: [] } : agenda.data} />
          <ComingUp bid={bid} currency={c.business.currency} />
          <Briefing bid={bid} items={c.briefing} />
        </div>
      </div>
    </div>
  );
}
