/** The whole business on one map: start from any customer or record and walk to everything linked to it. */
import type { ReactNode } from "react";
import { HubPage, useParam } from "@/components/kit";
import { useParams } from "@/lib/nav";
import { useBid } from "@/lib/queries";
import { ConnectsTab } from "./connects";
import { CustomerPage } from "./customer";
import { CustomersTab } from "./customers";
import { DatesTab } from "./dates";
import { ExportTab } from "./export";
import { hub } from "./meta";
import { onMap } from "./parts";
import { RecordTab } from "./record-tab";
import { ThingPage } from "./thing";
import { ThingsTab } from "./things";

const TABS: Record<string, (bid: string) => ReactNode> = {
  customers: (bid) => <CustomersTab bid={bid} />,
  things: (bid) => <ThingsTab bid={bid} />,
  dates: (bid) => <DatesTab bid={bid} />,
  links: (bid) => <ConnectsTab bid={bid} />,
  record: (bid) => <RecordTab bid={bid} />,
  export: (bid) => <ExportTab bid={bid} />,
};

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  const [asked] = useParam("kind");
  const kind = onMap(asked ?? "client");
  if (id && (kind === "client" || kind === "person")) return <CustomerPage key={id} bid={bid} id={id} />;
  if (id) return <ThingPage key={id} bid={bid} kind={kind} id={id} />;
  return (
    <HubPage
      title={hub.title}
      subtitle="Everything your business has, and how it hangs together. Start from a customer and walk to their invoices, jobs, contracts and messages."
      tabs={hub.tabs.map((t) => ({ id: t.id, label: t.label, render: () => TABS[t.id]?.(bid) }))}
    />
  );
}
