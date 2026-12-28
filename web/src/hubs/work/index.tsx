/** Work: the jobs being delivered, the customers they are for, suppliers, the team's time. */
import { useEffect } from "react";
import { HubPage, Loaded, Stat, Stats, useParam } from "@/components/kit";
import { EmptyState } from "@/components/ui";
import { recordPath } from "@/hubs/registry";
import { formatNumber } from "@/lib/format";
import { useParams } from "@/lib/nav";
import { bpath, useApi, useBid } from "@/lib/queries";
import { CustomersTab } from "./customers";
import { useCockpit } from "./data";
import { JobPage } from "./job";
import { JobsTab } from "./jobs";
import { supportPath, workPath } from "./links";
import { SettingsTab } from "./settings";
import { OrderPage, SuppliersTab } from "./suppliers";
import { TimeTab } from "./time";
import type { Found } from "./types";
import { Back, useGo } from "./words";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  const [tab] = useParam("tab");
  if (id) return <RecordPage bid={bid} id={id} />;
  // Questions and help articles were tabs here before Support had a page of its own: old links still arrive.
  if (tab && WAS_HERE.has(tab)) return <Move to={supportPath(bid, tab)} />;
  return <Hub bid={bid} />;
}

const WAS_HERE = new Set(["questions", "articles"]);

function Hub({ bid }: { bid: string }) {
  const n = useCockpit(bid).data?.numbers;
  const overdue = n?.overdue_tasks ?? 0;
  return (
    <HubPage
      title="Work"
      subtitle="The jobs you are delivering, the customers they are for, your suppliers and your team's time."
      tabs={[
        { id: "jobs", label: "Jobs", count: overdue, render: () => <JobsTab bid={bid} /> },
        { id: "customers", label: "Customers", render: () => <CustomersTab bid={bid} /> },
        { id: "time", label: "Team time", render: () => <TimeTab bid={bid} /> },
        { id: "suppliers", label: "Suppliers", render: () => <SuppliersTab bid={bid} /> },
        { id: "settings", label: "How we deliver", render: () => <SettingsTab bid={bid} /> },
      ]}
    >
      <Stats>
        <Stat label="Jobs under way" value={formatNumber(n?.active_projects)} />
        <Stat
          label="Steps overdue"
          value={formatNumber(n?.overdue_tasks)}
          tone={overdue > 0 ? "warning" : undefined}
          hint={overdue > 0 ? "Past their date and not done" : undefined}
        />
      </Stats>
    </HubPage>
  );
}

/** What lives on one of our own tabs. A question or a help article, by an old link, opens in Support. */
const WORK_KINDS = new Set(["vendor", "customer_onboarding"]);
const TAB_FOR: Record<string, string> = {
  vendor: "suppliers",
  customer_onboarding: "customers",
};

function Move({ to }: { to: string }) {
  const go = useGo();
  // biome-ignore lint/correctness/useExhaustiveDependencies: go once, when the place is known
  useEffect(() => {
    go(to, true);
  }, [to]);
  return null;
}

/** A link carries only an id. Ask the server what it is, then show that thing. */
function RecordPage({ bid, id }: { bid: string; id: string }) {
  const found = useApi<Found>(bpath(bid, `/ops/lookup/${id}`));
  if (found.error) {
    return (
      <div>
        <Back bid={bid} tab="jobs">
          Work
        </Back>
        <EmptyState
          title="This is no longer here"
          body="The link may be old, or the record was removed. Everything else is where you left it."
        />
      </div>
    );
  }
  return (
    <Loaded query={found}>
      {(f) => {
        if (f.kind === "project") return <JobPage bid={bid} id={f.id} />;
        if (f.kind === "purchase_order") return <OrderPage bid={bid} id={f.id} />;
        const elsewhere = WORK_KINDS.has(f.kind) ? null : recordPath(bid, f.kind, f.id);
        return <Move to={elsewhere ?? workPath(bid, TAB_FOR[f.kind] ?? "jobs")} />;
      }}
    </Loaded>
  );
}
