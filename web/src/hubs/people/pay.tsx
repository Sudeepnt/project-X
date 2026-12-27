/** Pay: each month's run and where it stands. Pay is worked out by the product; here you only read and approve. */
import { Banknote } from "lucide-react";
import { type Column, DataTable, LoadedList, Section } from "@/components/kit";
import { EmptyState } from "@/components/ui";
import { formatMoney, formatNumber } from "@/lib/format";
import { bpath, useList } from "@/lib/queries";
import { billsPath, decisionPath, decisionsPath } from "./links";
import { Go, Note, Pill, Waiting } from "./shared";
import type { PayRun } from "./types";
import { day, monthName, runWord } from "./words";

/** What happens next for a run, as one whole sentence. */
function next(r: PayRun): string {
  if (r.status === "draft") return "Waiting for your yes before anyone is paid.";
  if (r.status === "approved") return "Approved. The payment asks for its own yes before money moves.";
  if (r.status === "paid") return "Paid. Each person was emailed their payslip.";
  return runWord(r.status).label;
}

export function PayTab({ bid }: { bid: string }) {
  const list = useList<PayRun>(bpath(bid, "/people/payroll"));
  const waiting = (list.rows ?? []).filter((r) => r.status === "draft" && r.decision_id);
  const bills = billsPath(bid);
  const columns: Column<PayRun>[] = [
    {
      header: "Month",
      className: "whitespace-nowrap",
      cell: (r) => <span className="font-medium">{monthName(r.period)}</span>,
    },
    { header: "Pay day", className: "whitespace-nowrap", cell: (r) => day(r.pay_date) },
    { header: "People", align: "right", cell: (r) => formatNumber(r.employees) },
    {
      header: "Before deductions",
      align: "right",
      wide: true,
      cell: (r) => formatMoney(r.gross_minor, r.currency),
    },
    { header: "Held back", align: "right", wide: true, cell: (r) => formatMoney(r.withheld_minor, r.currency) },
    { header: "Paid out", align: "right", cell: (r) => formatMoney(r.net_minor, r.currency) },
    { header: "Status", cell: (r) => <Pill word={runWord(r.status)} /> },
    {
      header: "What happens next",
      cell: (r) => (
        <span className="text-foreground/80">
          {next(r)}{" "}
          {r.status === "draft" && r.decision_id ? (
            <Go to={decisionPath(bid, r.decision_id)}>Open the card</Go>
          ) : r.status === "approved" ? (
            <Go to={decisionsPath(bid)}>Open your decisions</Go>
          ) : null}
        </span>
      ),
    },
  ];
  return (
    <>
      {waiting.map((r) => (
        <div key={r.id} className="mb-5">
          <Waiting bid={bid} id={r.decision_id as string}>
            Pay for {monthName(r.period)} is worked out and waiting for your yes: {formatMoney(r.net_minor, r.currency)}{" "}
            to pay out on {day(r.pay_date)}.
          </Waiting>
        </div>
      ))}
      <Section
        title="Pay"
        subtitle="Each month's pay is worked out by itself late in the month, from salaries, joining and leaving dates and unpaid days off."
        flush
      >
        <LoadedList list={list} rows={3}>
          {(rows) => (
            <DataTable
              label="Pay runs"
              rows={rows}
              columns={columns}
              rowKey={(r) => r.id}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                <EmptyState
                  icon={<Banknote className="size-5" aria-hidden />}
                  title="No pay runs yet"
                  body="The first one appears late in the month once someone on the team has a salary. You then get a card to approve it."
                />
              }
            />
          )}
        </LoadedList>
      </Section>
      <Note>
        You say yes twice: once to the month's figures, then once to the payment itself.{" "}
        {bills ? <Go to={bills}>The payment shows as a bill in your books.</Go> : null} Who gets how much is on each
        person's payslip, emailed when the run is paid. The pay day, the share held back and the paid days off a year
        can't be changed from this page yet.
      </Note>
    </>
  );
}
