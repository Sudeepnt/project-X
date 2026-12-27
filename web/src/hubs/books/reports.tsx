/** Reports: profit over any days, what the business owns and owes, the monthly report, and plan against actual. */
import { useEffect, useState } from "react";
import { FormSheet, Loaded, MoneyInput, Section, useParam, useTab } from "@/components/kit";
import { Button, EmptyState, Field, Input, Segmented } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import { MonthlyReportView, OwnOwe, PlanTable, ProfitTable } from "./report-view";
import { MonthPicker, Note, TextLink, useBusiness } from "./shared";
import type { BalanceSheet, Close, MonthlyReport, Plan, Pnl } from "./types";
import { day, dayAfter, dayBefore, lastMonth, monthName, shiftMonth, thisMonth, today } from "./words";

const REPORTS = ["profit", "worth", "monthly", "plan"] as const;
const LABEL: Record<(typeof REPORTS)[number], string> = {
  profit: "Profit",
  worth: "Own and owe",
  monthly: "Monthly report",
  plan: "Plan against actual",
};

function Profit({ bid }: { bid: string }) {
  const { currency } = useBusiness(bid);
  const [from, setFrom] = useState(`${thisMonth()}-01`);
  const [to, setTo] = useState(today());
  const ok = from && to && from <= to;
  const pnl = useApi<Pnl>(ok ? bpath(bid, `/finance/reports/pnl?start=${from}&end=${dayAfter(to)}`) : null);
  const month = (period: string) => {
    setFrom(`${period}-01`);
    setTo(period === thisMonth() ? today() : dayBefore(`${shiftMonth(period, 1)}-01`));
  };
  return (
    <Section title="Profit" subtitle="Money in less costs, for the days you choose.">
      <div className="mb-5 flex flex-wrap items-end gap-3">
        <Field label="From">
          {(id) => (
            <Input
              id={id}
              type="date"
              value={from}
              max={to}
              onChange={(e) => setFrom(e.target.value)}
              className="w-auto"
            />
          )}
        </Field>
        <Field label="To">
          {(id) => (
            <Input
              id={id}
              type="date"
              value={to}
              min={from}
              onChange={(e) => setTo(e.target.value)}
              className="w-auto"
            />
          )}
        </Field>
        <div className="flex gap-2 pb-0.5">
          <Button size="sm" onClick={() => month(thisMonth())}>
            This month
          </Button>
          <Button size="sm" onClick={() => month(lastMonth())}>
            Last month
          </Button>
        </div>
      </div>
      {ok ? (
        <Loaded query={pnl} rows={2}>
          {(p) => (
            <>
              <p className="mb-4 text-[13px] text-muted-foreground">
                From {day(p.start, true)} to {day(dayBefore(p.end), true)}.
              </p>
              <ProfitTable pnl={p} currency={currency} />
            </>
          )}
        </Loaded>
      ) : (
        <Note>Choose a first day that is not after the last day.</Note>
      )}
    </Section>
  );
}

function Worth({ bid }: { bid: string }) {
  const { currency } = useBusiness(bid);
  const sheet = useApi<BalanceSheet>(bpath(bid, "/finance/reports/balance-sheet"));
  return (
    <Section title="What you own and owe" subtitle="As the books stand today.">
      <Loaded query={sheet} rows={2}>
        {(s) =>
          s.assets_minor || s.liabilities_minor || s.equity_minor ? (
            <OwnOwe sheet={s} currency={currency} />
          ) : (
            <EmptyState
              title="Nothing in the books yet"
              body="Once money comes in or a bill is added, what the business owns and owes shows here."
            />
          )
        }
      </Loaded>
    </Section>
  );
}

function Monthly({ bid }: { bid: string }) {
  const [param, setParam] = useParam("month");
  const closes = useApi<{ items: Close[] }>(bpath(bid, "/finance/bank/closes"));
  const latest = closes.data?.items.find((c) => c.status === "closed")?.period;
  const period = param && /^\d{4}-\d{2}$/.test(param) ? param : (latest ?? lastMonth());
  const report = useApi<MonthlyReport>(closes.data ? bpath(bid, `/finance/reports/management/${period}`) : null);
  return (
    <Section
      title={`Monthly report, ${monthName(period)}`}
      subtitle="The month beside the one before, cash, who owes you, and the plan. Made and filed in the data room when a month is closed."
    >
      <div className="mb-4">
        <MonthPicker value={period} onChange={setParam} />
      </div>
      <Loaded query={report} rows={3}>
        {(r) => (
          <>
            {r.closed === false ? (
              <Note className="mb-5">
                {monthName(period)} is not closed yet, so these numbers can still change and nothing is filed.{" "}
                <TextLink to={`/b/${bid}/books?tab=month&month=${period}`}>Go to month end</TextLink>
              </Note>
            ) : null}
            <MonthlyReportView report={r} />
            <p className="mt-5 text-[13px] text-muted-foreground">
              Profit and the plan are for the month. Cash, what customers owe and what the business owns and owes are as
              the books stand today.
            </p>
          </>
        )}
      </Loaded>
    </Section>
  );
}

function SetPlan({
  bid,
  period,
  plan,
  open,
  onClose,
}: {
  bid: string;
  period: string;
  plan: Plan;
  open: boolean;
  onClose: () => void;
}) {
  const currency = plan.currency ?? "USD";
  const [values, setValues] = useState<Record<string, number | null>>({});
  // biome-ignore lint/correctness/useExhaustiveDependencies: start from the saved plan each time the form opens
  useEffect(() => {
    if (open) setValues(Object.fromEntries(plan.lines.map((l) => [l.code, l.budget_minor])));
  }, [open, period]);
  const filled = Object.entries(values).filter(([, v]) => v != null) as [string, number][];
  const save = useAction(
    () => api.put(bpath(bid, `/finance/budget/${period}`), { lines: Object.fromEntries(filled) }),
    {
      invalidate: [bpath(bid, "/finance")],
      success: "Plan saved",
      onSuccess: onClose,
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={`Plan for ${monthName(period)}`}
      subtitle="What you expect to come in and to spend. Leave a line empty to plan nothing for it; a saved line is changed by typing a new amount."
      submit="Save the plan"
      pending={save.isPending}
      disabled={!filled.length}
      onSubmit={() => save.mutate()}
    >
      {(plan.accounts ?? []).map((a) => (
        <Field key={a.code} label={a.name} hint={a.kind === "income" ? "Money you expect to come in." : undefined}>
          {(id) => (
            <MoneyInput
              id={id}
              currency={currency}
              value={values[a.code] ?? null}
              onChange={(v) => setValues((old) => ({ ...old, [a.code]: v }))}
            />
          )}
        </Field>
      ))}
    </FormSheet>
  );
}

function PlanReport({ bid }: { bid: string }) {
  const [param, setParam] = useParam("month");
  const period = param && /^\d{4}-\d{2}$/.test(param) ? param : thisMonth();
  const plan = useApi<Plan>(bpath(bid, `/finance/budget/${period}`));
  const [editing, setEditing] = useState(false);
  const { currency } = useBusiness(bid);
  return (
    <Section
      title={`Plan against actual, ${monthName(period)}`}
      subtitle="What you planned for the month beside what the books show."
    >
      <div className="mb-4">
        <MonthPicker value={period} onChange={setParam} />
      </div>
      <Loaded query={plan} rows={2}>
        {(p) => (
          <>
            {p.lines.length ? (
              <PlanTable lines={p.lines} currency={p.currency ?? currency} />
            ) : (
              <EmptyState
                title="No plan for this month yet"
                body="Set what you expect to come in and to spend, and see during the month how the real numbers compare."
              />
            )}
            <div className={p.lines.length ? "mt-4" : "flex justify-center pb-6"}>
              <Button variant={p.lines.length ? "secondary" : "primary"} onClick={() => setEditing(true)}>
                {p.lines.length ? "Change the plan" : "Set the plan"}
              </Button>
            </div>
            <SetPlan bid={bid} period={period} plan={p} open={editing} onClose={() => setEditing(false)} />
          </>
        )}
      </Loaded>
    </Section>
  );
}

export function ReportsTab({ bid }: { bid: string }) {
  const [report, setReport] = useTab(REPORTS, "report");
  return (
    <>
      <div className="-mx-1 mb-5 overflow-x-auto px-1 pb-1 [scrollbar-width:none]">
        <Segmented
          value={report}
          onChange={setReport}
          options={REPORTS.map((r) => ({ value: r, label: LABEL[r] }))}
          className="whitespace-nowrap"
        />
      </div>
      {report === "profit" ? <Profit bid={bid} /> : null}
      {report === "worth" ? <Worth bid={bid} /> : null}
      {report === "monthly" ? <Monthly bid={bid} /> : null}
      {report === "plan" ? <PlanReport bid={bid} /> : null}
    </>
  );
}
