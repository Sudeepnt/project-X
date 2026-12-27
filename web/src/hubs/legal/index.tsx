/** Contracts and deadlines: agreements and their signing, every date not to miss, licences, policies and records. */
import { HubPage, Stat, Stats } from "@/components/kit";
import { useParams } from "@/lib/nav";
import { bpath, useApi, useBid, useMe } from "@/lib/queries";
import { AuditTab } from "./audit";
import { ClausesTab } from "./clauses";
import { ContractsTab } from "./contracts";
import { DeadlinesTab } from "./deadlines";
import { IpTab } from "./ip";
import { LicencesTab } from "./licences";
import { hub } from "./meta";
import { Go, hubPath } from "./parts";
import { PoliciesTab } from "./policies";
import { RecordPage } from "./record";
import { SettingsTab } from "./settings";
import type { CockpitNumbers } from "./types";

function Top({ bid }: { bid: string }) {
  const top = useApi<CockpitNumbers>(bpath(bid, "/cockpit"), { refetchInterval: 60_000 });
  const n = top.data?.numbers;
  if (!n) return null;
  const unsigned = n.unsigned_contracts ?? 0;
  const ending = n.contracts_ending_60d ?? 0;
  const due = n.compliance?.due_now ?? 0;
  const missed = n.compliance?.missed ?? 0;
  return (
    <Stats>
      <Stat
        label="Waiting to be signed"
        value={unsigned}
        tone={unsigned > 0 ? "warning" : undefined}
        hint={
          unsigned > 0 ? (
            <Go to={hubPath(bid)} search={{ tab: "contracts", show: "draft" }}>
              See them
            </Go>
          ) : (
            "Every contract is signed"
          )
        }
      />
      <Stat label="In force" value={n.active_contracts ?? 0} hint="Contracts running now" />
      <Stat
        label="Ending in 60 days"
        value={ending}
        tone={ending > 0 ? "warning" : undefined}
        hint={ending > 0 ? "Renew, or give notice in time" : "Nothing ends soon"}
      />
      <Stat
        label="Deadlines due now"
        value={due}
        tone={missed > 0 ? "critical" : due > 0 ? "warning" : undefined}
        hint={
          missed > 1 ? (
            <span className="text-destructive">{missed} were missed</span>
          ) : missed === 1 ? (
            <span className="text-destructive">1 was missed</span>
          ) : due > 0 ? (
            <Go to={hubPath(bid)} search={{ tab: "deadlines" }}>
              See what is due
            </Go>
          ) : (
            "Nothing is due"
          )
        }
      />
    </Stats>
  );
}

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  const me = useMe();
  const currency = me.data?.businesses.find((b) => b.id === bid)?.currency;
  if (id) return <RecordPage bid={bid} id={id} />;
  return (
    <HubPage
      title={hub.title}
      subtitle="Your agreements and every date you must not miss. Nothing is sent for signature without your yes, and nothing is filed for you: a person does that and marks it done."
      tabs={[
        { id: "contracts", label: "Contracts", render: () => <ContractsTab bid={bid} currency={currency} /> },
        { id: "deadlines", label: "Deadlines", render: () => <DeadlinesTab bid={bid} /> },
        { id: "licences", label: "Licences", render: () => <LicencesTab bid={bid} /> },
        { id: "ip", label: "Trademarks and domains", render: () => <IpTab bid={bid} /> },
        { id: "policies", label: "Policies and privacy", render: () => <PoliciesTab bid={bid} /> },
        { id: "clauses", label: "Standard wording", render: () => <ClausesTab bid={bid} /> },
        { id: "audit", label: "Records for your auditor", render: () => <AuditTab bid={bid} /> },
        { id: "settings", label: "Settings", render: () => <SettingsTab bid={bid} currency={currency} /> },
      ]}
    >
      <Top bid={bid} />
    </HubPage>
  );
}
