/** Books and reports: the bank, the bills, the month end, the reports worked out from them, tax and investors. */
import { useEffect } from "react";
import { HubPage } from "@/components/kit";
import { Skeleton } from "@/components/ui";
import { useNavigate, useParams } from "@/lib/nav";
import { bpath, useApi, useBid, useList } from "@/lib/queries";
import { BankTab } from "./bank";
import { BillsTab } from "./bills";
import { InvestorsTab } from "./investors";
import { hub } from "./meta";
import { MonthEndTab } from "./monthend";
import { OverviewTab } from "./overview";
import { ReportsTab } from "./reports";
import { SetupTab } from "./setup";
import { TaxTab } from "./tax";
import type { BankLine, LinesFirst } from "./types";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  return id ? <OpenRecord bid={bid} id={id} /> : <Books bid={bid} />;
}

function Books({ bid }: { bid: string }) {
  const toSort = useList<BankLine>(bpath(bid, "/finance/bank/transactions?status=unmatched"));
  const counts = (toSort.first as LinesFirst | undefined)?.counts;
  const render: Record<string, () => React.ReactNode> = {
    overview: () => <OverviewTab bid={bid} />,
    bank: () => <BankTab bid={bid} />,
    bills: () => <BillsTab bid={bid} />,
    month: () => <MonthEndTab bid={bid} />,
    reports: () => <ReportsTab bid={bid} />,
    tax: () => <TaxTab bid={bid} />,
    investors: () => <InvestorsTab bid={bid} />,
    setup: () => <SetupTab bid={bid} />,
  };
  return (
    <HubPage
      title={hub.title}
      subtitle="What came into the bank, what you owe, and the reports worked out from them."
      tabs={hub.tabs.map((t) => ({
        id: t.id,
        label: t.label,
        count: t.id === "bank" ? counts?.unmatched : null,
        render: render[t.id] ?? (() => null),
      }))}
    />
  );
}

/**
 * A link that names one record (/books/<id>): ask the server what it is and open it in its tab. An id nobody
 * knows, or a kind this page has no place for yet, lands on the overview.
 */
const PLACE: Record<string, (id: string, period: string | null) => Record<string, string>> = {
  bill: (id) => ({ tab: "bills", bill: id }),
  bank_transaction: (id) => ({ tab: "bank", line: id }),
  month_close: (_id, period) => ({ tab: "month", ...(period ? { month: period } : {}) }),
  tax_filing: (id) => ({ tab: "tax", return: id }),
  investor_update: (id) => ({ tab: "investors", update: id }),
  management_report: (_id, period) => ({ tab: "reports", report: "monthly", ...(period ? { month: period } : {}) }),
  cash_forecast: () => ({ tab: "overview" }),
  data_room_document: () => ({ tab: "investors" }),
  room_link: () => ({ tab: "investors" }),
};

function OpenRecord({ bid, id }: { bid: string; id: string }) {
  const navigate = useNavigate();
  const found = useApi<{ kind: string; period: string | null }>(bpath(bid, `/finance/records/${id}`));
  const search = found.data
    ? (PLACE[found.data.kind]?.(id, found.data.period) ?? { tab: "overview" })
    : found.error
      ? { tab: "overview" }
      : null;
  const target = search ? JSON.stringify(search) : null;
  useEffect(() => {
    if (target) navigate({ to: `/b/${bid}/books`, search: JSON.parse(target), replace: true } as never);
  }, [target, bid, navigate]);
  return (
    <div className="space-y-3" aria-busy>
      <Skeleton className="h-20" />
      <Skeleton className="h-20" />
    </div>
  );
}
