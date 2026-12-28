/** The first tab: the four numbers, the next 13 weeks of cash, and what is waiting for a person. */

import { Landmark } from "lucide-react";
import { Loaded, Section, Stat, Stats, useTab } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState } from "@/components/ui";
import { formatMoney, formatNumber } from "@/lib/format";
import { bpath, useApi, useList } from "@/lib/queries";
import { CashChart } from "./chart";
import { hub } from "./meta";
import { Note, TextLink, useBusiness } from "./shared";
import type {
  Accounts,
  BankLine,
  Bill,
  Checklist,
  Close,
  Forecast,
  InvestorUpdate,
  LinesFirst,
  Pnl,
  Runway,
  TaxReturn,
} from "./types";
import { day, lastMonth, monthName } from "./words";

const TABS = hub.tabs.map((t) => t.id);

/** Money on a tile: the exact figure while it fits, the short form (with the exact one a press away in Reports) when not. */
const tile = (minor: number, currency: string): string => {
  const exact = formatMoney(minor, currency);
  return exact.length <= 12 ? exact : formatMoney(minor, currency, { compact: true });
};

function Tile({ text }: { text: string }) {
  return <span className="whitespace-nowrap text-[19px] sm:text-[22px]">{text}</span>;
}

export function OverviewTab({ bid }: { bid: string }) {
  const { currency } = useBusiness(bid);
  const [, setTab] = useTab(TABS);
  const here = (tab: string) => `/b/${bid}/books?tab=${tab}`;
  const runway = useApi<Runway>(bpath(bid, "/finance/reports/runway"));
  const pnl = useApi<Pnl>(bpath(bid, "/finance/reports/pnl"));
  const forecast = useApi<Forecast>(bpath(bid, "/finance/forecast"));
  const accounts = useApi<Accounts>(bpath(bid, "/finance/bank/accounts"));
  const bills = useList<Bill>(bpath(bid, "/finance/bills?status=open,approved"));
  const toSort = useList<BankLine>(bpath(bid, "/finance/bank/transactions?status=unmatched"));
  const month = lastMonth();
  const check = useApi<Checklist>(bpath(bid, `/finance/bank/close/${month}`));
  const closes = useApi<{ items: Close[] }>(bpath(bid, "/finance/bank/closes"));
  const tax = useApi<{ items: TaxReturn[] }>(bpath(bid, "/finance/tax"));
  const updates = useApi<{ items: InvestorUpdate[] }>(bpath(bid, "/finance/investor-updates"));

  const open = bills.rows ?? [];
  const owed = open.filter((b) => b.currency === currency).reduce((sum, b) => sum + b.amount_minor, 0);
  const unsorted = (toSort.first as LinesFirst | undefined)?.counts?.unmatched ?? toSort.rows?.length ?? 0;
  const lastClose = closes.data?.items.find((c) => c.period === month);
  const toFile = (tax.data?.items ?? []).filter((t) => t.status !== "filed");
  const drafts = (updates.data?.items ?? []).filter((u) => u.status === "draft");
  const cardsWaiting = open.filter((b) => b.status === "open" && b.decision_id).length;

  const needs: { key: string; text: string; to: string; card?: string }[] = [];
  if (unsorted === 1) needs.push({ key: "sort", text: "1 bank line is waiting to be sorted", to: here("bank") });
  if (unsorted > 1)
    needs.push({
      key: "sort",
      text: `${formatNumber(unsorted)} bank lines are waiting to be sorted`,
      to: here("bank"),
    });
  if (lastClose?.status === "proposed" && lastClose.decision_id)
    needs.push({
      key: "close",
      text: `Closing ${monthName(month)} is waiting for a yes`,
      to: here("month"),
      card: lastClose.decision_id,
    });
  else if (check.data?.ready && lastClose?.status !== "closed")
    needs.push({ key: "close", text: `${monthName(month)} is ready to be closed`, to: here("month") });
  for (const t of toFile.slice(0, 2))
    needs.push({
      key: `tax-${t.id}`,
      text: `The ${t.tax_name} return is due on ${day(t.due_date, true)}`,
      to: here("tax"),
    });
  for (const u of drafts.slice(0, 2))
    needs.push({
      key: `up-${u.id}`,
      text: `The investor update for ${monthName(u.period)} is waiting for your words`,
      to: here("investors"),
    });
  if (cardsWaiting === 1)
    needs.push({ key: "bills", text: "1 bill is waiting for a yes to be paid", to: here("bills") });
  if (cardsWaiting > 1)
    needs.push({
      key: "bills",
      text: `${formatNumber(cardsWaiting)} bills are waiting for a yes to be paid`,
      to: here("bills"),
    });

  const nothingYet =
    accounts.data?.items.length === 0 &&
    bills.rows?.length === 0 &&
    runway.data?.cash_minor === 0 &&
    !pnl.data?.net_minor;
  if (nothingYet)
    return (
      <Section title="Your books">
        <EmptyState
          icon={<Landmark className="size-5" aria-hidden />}
          title="Nothing in your books yet"
          body="Add the bank account your business uses and upload a statement. Cash, profit and the forecast are worked out from there."
          action={
            <Button variant="primary" onClick={() => setTab("bank")}>
              Add bank account
            </Button>
          }
        />
      </Section>
    );

  return (
    <>
      <Stats>
        <Stat
          label="Cash in the bank"
          value={runway.data ? <Tile text={tile(runway.data.cash_minor, currency)} /> : "…"}
          hint="As the books show it today"
        />
        <Stat
          label="Profit this month"
          value={pnl.data ? <Tile text={tile(pnl.data.net_minor, currency)} /> : "…"}
          tone={pnl.data && pnl.data.net_minor < 0 ? "critical" : undefined}
          hint={pnl.data && pnl.data.net_minor < 0 ? "More went out than came in" : "Money in less costs, so far"}
        />
        <Stat
          label="Cash lasts"
          value={
            !runway.data
              ? "…"
              : runway.data.months == null
                ? "Not losing cash"
                : runway.data.months === 1
                  ? "1 month"
                  : `${runway.data.months} months`
          }
          hint={
            runway.data?.months == null
              ? "Over the last three full months"
              : `Losing about ${formatMoney(runway.data.monthly_burn_minor, currency)} a month`
          }
          tone={runway.data?.months != null && runway.data.months < 6 ? "warning" : undefined}
        />
        <Stat
          label="Bills to pay"
          value={bills.rows ? <Tile text={tile(owed, currency)} /> : "…"}
          hint={
            !bills.rows
              ? undefined
              : bills.hasMore
                ? `The first ${formatNumber(open.length)} bills`
                : open.length === 1
                  ? "1 bill"
                  : `${formatNumber(open.length)} bills`
          }
        />
      </Stats>

      {needs.length ? (
        <Section title="Needs you" flush>
          <ul className="divide-y divide-border border-t border-border">
            {needs.map((n) => (
              <li key={n.key} className="px-5 py-3 text-sm">
                <span className="flex items-center justify-between gap-4">
                  <span>{n.text}</span>
                  <TextLink to={n.to}>Open</TextLink>
                </span>
                {n.card ? <CardHere bid={bid} id={n.card} className="mt-2" /> : null}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      <Section
        title="The next 13 weeks of cash"
        subtitle="What is in the bank, plus what customers owe when they usually pay, less the bills, pay day and your usual spending."
      >
        <Loaded query={forecast} rows={2}>
          {(f) => (
            <>
              {f.runs_out ? (
                <Note tone="critical" className="mb-4">
                  Cash may run out in the week of {day(f.lowest_week, true)}. The lowest point is{" "}
                  <span className="font-medium tabular">{formatMoney(f.lowest_minor, f.currency)}</span>.
                </Note>
              ) : null}
              <CashChart weeks={f.weeks} currency={f.currency} start={f.start_cash_minor} />
              <ul className="mt-4 space-y-1 text-[13px] text-muted-foreground">
                {f.customers_pay_days_late > 0 ? (
                  <li>
                    {f.customers_pay_days_late === 1
                      ? "Your customers usually pay 1 day late, and the forecast counts on that."
                      : `Your customers usually pay ${formatNumber(f.customers_pay_days_late)} days late, and the forecast counts on that.`}
                  </li>
                ) : null}
                {f.usual_monthly_spend_minor > 0 ? (
                  <li>
                    Spending that does not come as a bill is counted at about{" "}
                    {formatMoney(f.usual_monthly_spend_minor, f.currency)} a month, from the last three months.
                  </li>
                ) : null}
                {f.past_error_bp != null ? (
                  <li>Earlier forecasts were off by about {formatNumber(f.past_error_bp / 100)}% four weeks on.</li>
                ) : (
                  <li>How far off earlier forecasts were shows here once one is four weeks old.</li>
                )}
              </ul>
            </>
          )}
        </Loaded>
      </Section>
    </>
  );
}
