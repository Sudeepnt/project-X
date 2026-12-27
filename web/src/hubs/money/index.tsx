/** Getting paid: quotes, invoices, the money that came in, credits, repeat billing and charging by use. */
import { Banknote, CircleCheck, Clock, FileText } from "lucide-react";
import type { ReactNode } from "react";
import { HubPage, Loaded, Stat, Stats } from "@/components/kit";
import { formatMoney } from "@/lib/format";
import { useParams } from "@/lib/nav";
import { bpath, useApi, useBid } from "@/lib/queries";
import { CreditsTab } from "./credits";
import { InvoicesTab } from "./invoices";
import { settingsLink } from "./links";
import { hub } from "./meta";
import { Go, Notice } from "./parts";
import { PaymentsTab } from "./payments";
import { QuotesTab } from "./quotes";
import { RecordPage } from "./record";
import { SubscriptionsTab } from "./subscriptions";
import type { Receivables } from "./types";
import { UsageTab } from "./usage";

function openInvoices(n: number): string {
  if (n === 0) return "Nothing is waiting to be paid";
  if (n === 1) return "1 invoice not yet paid";
  return `${n} invoices not yet paid`;
}

function Top({ bid, info }: { bid: string; info: Receivables }) {
  const [own, ...others] = info.totals;
  if (!own) return null;
  const settings = settingsLink(bid);
  return (
    <>
      <Stats>
        <Stat
          label="Owed to you"
          icon={<FileText />}
          value={formatMoney(own.owed_minor, own.currency)}
          hint={openInvoices(own.open_invoices)}
        />
        <Stat
          label="Overdue"
          icon={<Clock />}
          value={formatMoney(own.overdue_minor, own.currency)}
          tone={own.overdue_minor > 0 ? "critical" : undefined}
          hint={own.overdue_minor > 0 ? "Past the day it was due" : "Nothing is late"}
        />
        <Stat
          label="Received this month"
          icon={<Banknote />}
          value={formatMoney(own.received_month_minor, own.currency)}
          hint="Refunds taken off"
        />
        <Stat
          label="Waiting for your yes"
          icon={<CircleCheck />}
          value={info.waiting_for_yes}
          tone={info.waiting_for_yes > 0 ? "warning" : undefined}
          hint={
            info.waiting_for_yes > 0 ? (
              <Go to={`/b/${bid}/decisions`}>Open your decisions</Go>
            ) : (
              "Nothing here needs you right now"
            )
          }
        />
      </Stats>
      {others.length ? (
        <Notice>
          <span className="font-medium">In other currencies: </span>
          <ul className="mt-1 space-y-0.5">
            {others.map((t) => (
              <li key={t.currency}>
                {formatMoney(t.owed_minor, t.currency)} owed to you, {formatMoney(t.received_month_minor, t.currency)}{" "}
                received this month
              </li>
            ))}
          </ul>
        </Notice>
      ) : null}
      {!info.says_how_to_pay && !info.takes_online_payments ? (
        <Notice tone="warning">
          Your invoices don't say how to pay yet.{" "}
          <Go to={settings.to} search={settings.search}>
            Add your bank details
          </Go>{" "}
          or <Go to={`/b/${bid}/tools`}>connect a payment provider</Go>.
        </Notice>
      ) : null}
    </>
  );
}

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  const top = useApi<Receivables>(bpath(bid, "/finance/receivables"), { refetchInterval: 30_000 });
  if (id) return <RecordPage bid={bid} id={id} info={top.data} />;
  const tab = (render: (info: Receivables) => ReactNode) => () => (
    <Loaded query={top} rows={3}>
      {render}
    </Loaded>
  );
  return (
    <HubPage
      title={hub.title}
      subtitle="Quotes, invoices and the money coming in. Nothing reaches a customer, and no credit is given, without your yes."
      tabs={[
        { id: "invoices", label: "Invoices", render: tab((info) => <InvoicesTab bid={bid} info={info} />) },
        { id: "quotes", label: "Quotes", render: tab((info) => <QuotesTab bid={bid} info={info} />) },
        { id: "payments", label: "Payments", render: tab((info) => <PaymentsTab bid={bid} info={info} />) },
        { id: "credits", label: "Credits and refunds", render: tab(() => <CreditsTab bid={bid} />) },
        {
          id: "subscriptions",
          label: "Subscriptions",
          render: tab((info) => <SubscriptionsTab bid={bid} info={info} />),
        },
        { id: "usage", label: "Charging by use", render: tab((info) => <UsageTab bid={bid} info={info} />) },
      ]}
    >
      {top.data ? <Top bid={bid} info={top.data} /> : null}
    </HubPage>
  );
}
