/**
 * How the reports are drawn: profit, what the business owns and owes, plan against actual, and the monthly
 * report made of them. Used by the Reports tab and by the page an investor opens from a data room link, so it
 * reads nothing itself: it only draws what it is given.
 */

import { Check, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { ScrollX } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatMoney } from "@/lib/format";
import { Bars } from "./chart";
import { Row } from "./shared";
import type { BalanceSheet, MonthlyReport, PlanLine, Pnl } from "./types";
import { ageName, byAge, monthName, monthShort, sheetGroup, shiftMonth } from "./words";

function Block({ title, children, className }: { title: string; children: ReactNode; className?: string }) {
  return (
    <section className={className}>
      <h3 className="eyebrow mb-1.5 text-muted-foreground">{title}</h3>
      {children}
    </section>
  );
}

export function ProfitTable({ pnl, currency }: { pnl: Pnl; currency: string }) {
  const money = (n: number) => formatMoney(n, currency);
  const income = Object.entries(pnl.income);
  const costs = Object.entries(pnl.expenses);
  return (
    <div className="grid gap-x-10 gap-y-6 md:grid-cols-2">
      <Block title="Money in">
        <div className="divide-y divide-border">
          {income.length ? (
            income.map(([name, v]) => <Row key={name} label={name} value={money(v)} />)
          ) : (
            <p className="py-2 text-sm text-muted-foreground">Nothing came in over these days.</p>
          )}
          <Row label="All money in" value={money(pnl.total_income_minor)} strong />
        </div>
      </Block>
      <Block title="Costs">
        <div className="divide-y divide-border">
          {costs.length ? (
            costs.map(([name, v]) => <Row key={name} label={name} value={money(v)} />)
          ) : (
            <p className="py-2 text-sm text-muted-foreground">No costs over these days.</p>
          )}
          <Row label="All costs" value={money(pnl.total_expenses_minor)} strong />
        </div>
      </Block>
      <div className="rounded-xl bg-muted px-4 md:col-span-2">
        <Row
          label={pnl.net_minor < 0 ? "Loss (costs were more than money in)" : "Profit (money in less costs)"}
          value={money(pnl.net_minor)}
          strong
          tone={pnl.net_minor < 0 ? "critical" : undefined}
        />
      </div>
    </div>
  );
}

export function OwnOwe({ sheet, currency }: { sheet: BalanceSheet; currency: string }) {
  const money = (n: number) => formatMoney(n, currency);
  const lines = sheet.lines;
  const of = (kind: string) => (lines ?? []).filter((l) => l.kind === kind);
  const totals: Record<string, number> = {
    asset: sheet.assets_minor,
    liability: sheet.liabilities_minor,
    equity: sheet.equity_minor,
  };
  return (
    <div>
      <div className="grid gap-x-10 gap-y-6 md:grid-cols-3">
        {["asset", "liability", "equity"].map((kind) => (
          <Block key={kind} title={sheetGroup(kind)}>
            <div className="divide-y divide-border">
              {of(kind).map((l) => (
                <Row key={l.code} label={l.name} value={money(l.amount_minor)} />
              ))}
              {kind === "equity" && lines && sheet.profit_so_far_minor !== undefined ? (
                <Row
                  label={sheet.profit_so_far_minor < 0 ? "Loss so far" : "Profit so far"}
                  value={money(sheet.profit_so_far_minor)}
                />
              ) : null}
              <Row label="Total" value={money(totals[kind] ?? 0)} strong />
            </div>
          </Block>
        ))}
      </div>
      <p
        className={cn(
          "mt-4 flex items-center gap-1.5 text-[13px]",
          sheet.balanced ? "text-success" : "text-destructive",
        )}
      >
        {sheet.balanced ? <Check className="size-4" aria-hidden /> : <TriangleAlert className="size-4" aria-hidden />}
        {sheet.balanced
          ? "It adds up: what the business owns equals what it owes plus the owners' part."
          : "It does not add up: what the business owns should equal what it owes plus the owners' part."}
      </p>
    </div>
  );
}

/** Over or under the plan, and whether that is the good side for this line. */
function difference(l: PlanLine, currency: string): { text: string; tone?: "good" | "critical" } {
  const amount = formatMoney(Math.abs(l.variance_minor), currency);
  if (l.variance_minor === 0) return { text: "On plan" };
  const over = l.variance_minor > 0;
  const good = l.kind === "income" ? over : l.kind === "expense" ? !over : undefined;
  return {
    text: over ? `${amount} over` : `${amount} under`,
    tone: good === undefined ? undefined : good ? "good" : "critical",
  };
}

export function PlanTable({ lines, currency }: { lines: PlanLine[]; currency: string }) {
  const money = (n: number) => formatMoney(n, currency);
  const tone = (d: { tone?: "good" | "critical" }) =>
    cn(d.tone === "good" && "text-success", d.tone === "critical" && "text-destructive");
  return (
    <>
      <ul className="divide-y divide-border text-sm sm:hidden" aria-label="Plan against actual">
        {lines.map((l) => {
          const d = difference(l, currency);
          return (
            <li key={l.code} className="py-2.5">
              <span className="flex items-baseline justify-between gap-3">
                <span className="font-medium">{l.account}</span>
                <span className={cn("shrink-0 tabular", tone(d))}>{d.text}</span>
              </span>
              <span className="mt-0.5 flex flex-wrap gap-x-4 text-[13px] text-foreground/80 tabular">
                <span>
                  <span className="text-muted-foreground">Plan: </span>
                  {money(l.budget_minor)}
                </span>
                <span>
                  <span className="text-muted-foreground">Actual: </span>
                  {money(l.actual_minor)}
                </span>
              </span>
            </li>
          );
        })}
      </ul>
      <table className="hidden w-full text-sm sm:table" aria-label="Plan against actual">
        <thead>
          <tr className="eyebrow text-muted-foreground">
            <th scope="col" className="py-2 text-start font-normal">
              Line
            </th>
            <th scope="col" className="py-2 text-end font-normal">
              Plan
            </th>
            <th scope="col" className="py-2 text-end font-normal">
              Actual
            </th>
            <th scope="col" className="py-2 text-end font-normal">
              Difference
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border border-t border-border tabular">
          {lines.map((l) => {
            const d = difference(l, currency);
            return (
              <tr key={l.code}>
                <td className="py-2">{l.account}</td>
                <td className="py-2 text-end">{money(l.budget_minor)}</td>
                <td className="py-2 text-end">{money(l.actual_minor)}</td>
                <td className={cn("py-2 text-end", tone(d))}>{d.text}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}

/** One month, as it is filed in the data room: profit beside the month before, cash, who owes, plan, own and owe. */
export function MonthlyReportView({ report }: { report: MonthlyReport }) {
  const cur = report.currency;
  const money = (n: number) => formatMoney(n, cur);
  const now = report.profit_and_loss;
  const before = report.previous_month;
  const month = monthName(report.period);
  const monthBefore = monthName(shiftMonth(report.period, -1));
  const names = [...new Set([...Object.keys(now.income), ...Object.keys(before.income)])];
  const costNames = [...new Set([...Object.keys(now.expenses), ...Object.keys(before.expenses)])];
  const ages = byAge(Object.entries(report.receivables_by_age));
  const owed = ages.reduce((sum, [, v]) => sum + v, 0);
  const two = (label: string, a: number, b: number, strong?: boolean, key?: string) => (
    <tr key={key ?? label} className={cn(strong && "font-semibold")}>
      <td className={cn("py-2", !strong && "text-foreground/80")}>{label}</td>
      <td className={cn("py-2 ps-3 text-end", a < 0 && "text-destructive")}>{money(a)}</td>
      <td className="py-2 ps-3 text-end text-foreground/80">{money(b)}</td>
    </tr>
  );
  return (
    <div className="space-y-8">
      <Block title="Profit">
        <ScrollX label="The report">
          <table className="w-full text-[13px] tabular sm:text-sm" aria-label="Profit this month and the month before">
            <thead>
              <tr className="eyebrow text-muted-foreground">
                <th scope="col" className="py-2 text-start font-normal">
                  Line
                </th>
                <th scope="col" className="py-2 ps-3 text-end font-normal">
                  {monthShort(report.period)}
                </th>
                <th scope="col" className="py-2 ps-3 text-end font-normal">
                  {monthShort(shiftMonth(report.period, -1))}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border border-t border-border">
              {names.map((n) => two(n, now.income[n] ?? 0, before.income[n] ?? 0, false, `in-${n}`))}
              {two("All money in", now.total_income_minor, before.total_income_minor, true)}
              {costNames.map((n) => two(n, now.expenses[n] ?? 0, before.expenses[n] ?? 0, false, `out-${n}`))}
              {two("All costs", now.total_expenses_minor, before.total_expenses_minor, true)}
              {two("Profit", now.net_minor, before.net_minor, true)}
            </tbody>
          </table>
        </ScrollX>
        <div className="mt-4 grid gap-6 sm:grid-cols-2">
          <div>
            <p className="mb-2 text-[13px] text-muted-foreground">Money in</p>
            <Bars
              currency={cur}
              rows={[
                { label: month, value: now.total_income_minor },
                { label: monthBefore, value: before.total_income_minor, tone: "muted" },
              ]}
            />
          </div>
          <div>
            <p className="mb-2 text-[13px] text-muted-foreground">Costs</p>
            <Bars
              currency={cur}
              rows={[
                { label: month, value: now.total_expenses_minor },
                { label: monthBefore, value: before.total_expenses_minor, tone: "muted" },
              ]}
            />
          </div>
        </div>
      </Block>

      <div className="grid gap-x-10 gap-y-8 md:grid-cols-2">
        <Block title="Cash">
          <div className="divide-y divide-border">
            <Row label="Cash in the bank" value={money(report.runway.cash_minor)} strong />
            <Row
              label="Cash lost a month, on average"
              value={report.runway.monthly_burn_minor ? money(report.runway.monthly_burn_minor) : "None"}
            />
            <Row
              label="How long the cash lasts"
              value={
                report.runway.months == null
                  ? "Not losing cash"
                  : report.runway.months === 1
                    ? "1 month"
                    : `${report.runway.months} months`
              }
            />
          </div>
        </Block>
        <Block title="Customers owe, by how late">
          <div className="divide-y divide-border">
            {ages.map(([key, v]) => (
              <Row key={key} label={ageName(key)} value={money(v)} />
            ))}
            <Row label="All that customers owe" value={money(owed)} strong />
          </div>
        </Block>
      </div>

      <Block title="Plan against actual">
        {report.budget_variance.length ? (
          <PlanTable lines={report.budget_variance} currency={cur} />
        ) : (
          <p className="py-2 text-sm text-muted-foreground">No plan was set for this month.</p>
        )}
      </Block>

      <div>
        <OwnOwe sheet={report.balance_sheet} currency={cur} />
      </div>
    </div>
  );
}
