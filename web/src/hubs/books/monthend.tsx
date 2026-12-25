/** Month end: the checklist, closing the month (which asks for a yes), and the months already closed. */
import { Check, X } from "lucide-react";
import { useState } from "react";
import { DataTable, Loaded, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatMoney, formatNumber } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { booksPaths, MonthPicker, Note, Row, TextLink, useBusiness, useRefreshSoon, Waiting } from "./shared";
import type { Checklist, Close } from "./types";
import { cardPath, checkWords, closeStatus, lastMonth, monthName, thisMonth } from "./words";

function CheckLine({ bid, name, ok, list }: { bid: string; name: string; ok: boolean; list: Checklist }) {
  const { currency } = useBusiness(bid);
  let more: React.ReactNode = null;
  if (!ok && name === "every_bank_line_matched_or_set_aside")
    more = (
      <>
        {list.unmatched === 1 ? "1 line is left." : `${formatNumber(list.unmatched)} lines are left.`}{" "}
        <TextLink to={`/b/${bid}/books?tab=bank`}>Sort them</TextLink>
      </>
    );
  if (!ok && name === "a_bank_account_is_connected")
    more = <TextLink to={`/b/${bid}/books?tab=bank`}>Add it in Bank</TextLink>;
  if (!ok && name === "books_agree_with_the_bank")
    more =
      list.difference_minor == null
        ? "The bank's own balance is not known: the statements for this month have no balance column."
        : `They differ by ${formatMoney(Math.abs(list.difference_minor), currency)}. Usually a bank line is missing, sorted to the wrong thing, or set aside.`;
  if (!ok && name === "no_draft_invoices_left_in_the_month")
    more = (
      <>
        {list.draft_invoices === 1
          ? "1 invoice is still a draft."
          : `${formatNumber(list.draft_invoices)} invoices are still drafts.`}{" "}
        <TextLink to={`/b/${bid}/money`}>Send or remove them</TextLink>
      </>
    );
  return (
    <li className="flex gap-3 px-5 py-3">
      <span
        className={`mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full ${ok ? "bg-[var(--good-soft)] text-good" : "bg-[var(--critical-soft)] text-critical"}`}
        aria-hidden
      >
        {ok ? <Check className="size-3.5" /> : <X className="size-3.5" />}
      </span>
      <span className="min-w-0 text-[14.5px]">
        <span className="sr-only">{ok ? "Done: " : "Not done: "}</span>
        {checkWords(name, ok)}
        {more ? <span className="mt-0.5 block text-[13px] text-muted">{more}</span> : null}
      </span>
    </li>
  );
}

function CloseBox({
  bid,
  period,
  list,
  row,
  lockedBy,
}: {
  bid: string;
  period: string;
  list: Checklist;
  row: Close | undefined;
  /** A later month that is closed: the books are locked through it, so this month cannot be closed again. */
  lockedBy: string | undefined;
}) {
  const soon = useRefreshSoon(bid);
  const card = useApi<{ status: string }>(row?.decision_id ? bpath(bid, `/decisions/${row.decision_id}`) : null);
  const [asked, setAsked] = useState<string | null>(null);
  const close = useAction(() => api.post<Close>(bpath(bid, `/finance/bank/close/${period}`)), {
    invalidate: booksPaths(bid),
    onSuccess: (r) => setAsked(r.decision_id),
  });
  const reopen = useAction(() => api.post(bpath(bid, `/decisions/${row?.decision_id}/undo`)), {
    invalidate: booksPaths(bid),
    success: "Reopening the month",
    onSuccess: soon,
  });
  const ended = period < thisMonth();
  const waitingId = row?.status === "proposed" && card.data?.status === "pending" ? row.decision_id : asked;

  if (row?.status === "closed")
    return (
      <div className="space-y-3">
        <Note tone="good">
          {monthName(period)} is closed. Nothing can be dated in this month any more.{" "}
          <TextLink to={`/b/${bid}/books?tab=reports&report=monthly&month=${period}`}>See the month's report</TextLink>
        </Note>
        {row.decision_id ? (
          <Button
            variant="ghost"
            loading={reopen.isPending}
            onClick={async () => {
              const sure = await ask({
                title: `Reopen ${monthName(period)}?`,
                body: "Entries can be dated in this month again, and it will need closing once more.",
                confirmLabel: "Reopen the month",
              });
              if (sure) reopen.mutate();
            }}
          >
            Reopen the month
          </Button>
        ) : null}
      </div>
    );
  if (lockedBy)
    return (
      <Note>
        {monthName(lockedBy)} is closed, and that locks every month before it, {monthName(period)} included. To close
        this month by itself, reopen the later month first.
      </Note>
    );
  if (waitingId)
    return (
      <Waiting bid={bid} id={waitingId}>
        Closing {monthName(period)} is waiting for a yes. Once it is given the month is locked and its report is made.
      </Waiting>
    );
  return (
    <div className="space-y-3">
      {row?.status === "proposed" && card.data && card.data.status !== "pending" && row.decision_id ? (
        <Note>
          The last request to close this month was not carried out.{" "}
          <TextLink to={cardPath(bid, row.decision_id)}>See what happened</TextLink>
        </Note>
      ) : null}
      {!ended ? <Note>A month can be closed once it has ended.</Note> : null}
      {ended && !list.ready ? <Note>Finish what is marked above, then the month can be closed.</Note> : null}
      <Button
        variant="primary"
        disabled={!ended || !list.ready}
        loading={close.isPending}
        onClick={() => close.mutate()}
      >
        Close the month
      </Button>
      <p className="text-[13px] text-muted">
        Closing asks for a yes first. After it, nothing can be dated in the month, its report is made and filed in the
        data room, and a draft update for your investors is written if you have listed any.
      </p>
    </div>
  );
}

export function MonthEndTab({ bid }: { bid: string }) {
  const { currency } = useBusiness(bid);
  const [param, setParam] = useParam("month");
  const period = param && /^\d{4}-\d{2}$/.test(param) ? param : lastMonth();
  const list = useApi<Checklist>(bpath(bid, `/finance/bank/close/${period}`));
  const closes = useApi<{ items: Close[] }>(bpath(bid, "/finance/bank/closes"));
  const row = closes.data?.items.find((c) => c.period === period);
  const lockedBy =
    row?.status === "closed"
      ? undefined
      : closes.data?.items.find((c) => c.status === "closed" && c.period > period)?.period;
  return (
    <>
      <Section
        title={`Closing ${monthName(period)}`}
        subtitle="A month is closed when the bank and the books agree. Closed months cannot change, so the reports made from them stay true."
        flush
      >
        <div className="px-5 pb-3">
          <MonthPicker value={period} onChange={setParam} />
        </div>
        <Loaded query={list} rows={2}>
          {(c) => (
            <>
              <ul className="divide-y divide-hairline border-t border-hairline">
                {Object.entries(c.checks).map(([name, ok]) => (
                  <CheckLine key={name} bid={bid} name={name} ok={ok} list={c} />
                ))}
              </ul>
              <div className="grid gap-x-10 border-t border-hairline px-5 py-3 sm:grid-cols-2">
                <div className="divide-y divide-hairline">
                  <Row
                    label="Cash at the end of the month, by the bank"
                    value={c.bank_balance_minor == null ? "Not known" : formatMoney(c.bank_balance_minor, currency)}
                  />
                  <Row
                    label="Cash at the end of the month, by the books"
                    value={formatMoney(c.book_cash_minor, currency)}
                  />
                </div>
                <div className="divide-y divide-hairline">
                  <Row
                    label="Difference"
                    strong
                    tone={c.difference_minor ? "critical" : undefined}
                    value={c.difference_minor == null ? "Not known" : formatMoney(c.difference_minor, currency)}
                  />
                </div>
              </div>
              <div className="border-t border-hairline px-5 py-4">
                <CloseBox bid={bid} period={period} list={c} row={row} lockedBy={lockedBy} />
              </div>
            </>
          )}
        </Loaded>
      </Section>

      <Section title="Months so far" flush>
        <Loaded query={closes} rows={1}>
          {(d) => (
            <DataTable
              label="Months closed or waiting"
              rows={d.items}
              rowKey={(c) => c.id}
              onRowClick={(c) => setParam(c.period)}
              columns={[
                { header: "Month", cell: (c) => monthName(c.period) },
                {
                  header: "Status",
                  cell: (c) => <Badge tone={closeStatus(c.status).tone}>{closeStatus(c.status).label}</Badge>,
                },
                {
                  header: "Profit",
                  align: "right",
                  cell: (c) =>
                    c.report?.profit_and_loss
                      ? formatMoney(c.report.profit_and_loss.net_minor, currency)
                      : "Not worked out",
                },
                {
                  header: "Closed",
                  wide: true,
                  cell: (c) =>
                    c.status !== "closed" || c.days_to_close == null
                      ? "Not yet"
                      : c.days_to_close === 1
                        ? "1 day after the month ended"
                        : `${formatNumber(c.days_to_close)} days after the month ended`,
                },
              ]}
              empty={
                <EmptyState
                  title="No month has been closed yet"
                  body="When last month's checklist above is all done, close it. The product also asks by itself once a month is ready."
                />
              }
            />
          )}
        </Loaded>
      </Section>
    </>
  );
}
