/** Sales: the deals that need a push, proposals, leads, meetings, prices, partners and how it is going. */
import type { ReactNode } from "react";
import { HubPage, Loaded } from "@/components/kit";
import { EmptyState } from "@/components/ui";
import { useParams } from "@/lib/nav";
import { useApi, useBid } from "@/lib/queries";
import { spath, useOverview } from "./data";
import { DealPage } from "./deal";
import { DealsTab } from "./deals";
import { LeadPage } from "./lead";
import { LeadsTab } from "./leads";
import { MeetingPage } from "./meeting";
import { MeetingsTab } from "./meetings";
import { hub } from "./meta";
import { PartnersTab } from "./partners";
import { Back } from "./parts";
import { PricesTab } from "./prices";
import { ProposalsTab } from "./proposals";
import { ResultsTab } from "./results";
import type { Overview } from "./types";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  return id ? <RecordPage bid={bid} id={id} /> : <Hub bid={bid} />;
}

function Hub({ bid }: { bid: string }) {
  const top = useOverview(bid);
  const tab = (Tab: (props: { bid: string; info: Overview }) => ReactNode) => () => (
    <Loaded query={top} rows={4}>
      {(info) => <Tab bid={bid} info={info} />}
    </Loaded>
  );
  const label = (id: string) => hub.tabs.find((t) => t.id === id)?.label ?? id;
  return (
    <HubPage
      title={hub.title}
      subtitle="See which deals need a push, and send the proposal. Nothing goes out without your yes."
      tabs={[
        { id: "deals", label: label("deals"), count: top.data?.need_a_look, render: tab(DealsTab) },
        { id: "proposals", label: label("proposals"), render: tab(ProposalsTab) },
        { id: "leads", label: label("leads"), render: tab(LeadsTab) },
        { id: "meetings", label: label("meetings"), render: tab(MeetingsTab) },
        { id: "prices", label: label("prices"), render: tab(PricesTab) },
        { id: "partners", label: label("partners"), render: tab(PartnersTab) },
        { id: "results", label: label("results"), render: tab(ResultsTab) },
      ]}
    />
  );
}

/** A link carries only an id. Ask the server what it is, then show that thing. */
function RecordPage({ bid, id }: { bid: string; id: string }) {
  const top = useOverview(bid);
  const found = useApi<{ kind: string; id: string }>(spath(bid, `/lookup/${id}`));
  if (found.error && !found.data)
    return (
      <div>
        <Back bid={bid} tab="deals">
          Sales
        </Back>
        <EmptyState
          title="This is no longer here"
          body="The link may be old, or the record was removed. Everything else is where you left it."
        />
      </div>
    );
  return (
    <Loaded query={top}>
      {(info) => (
        <Loaded query={found}>
          {(f) => {
            if (f.kind === "deal") return <DealPage bid={bid} id={f.id} info={info} />;
            if (f.kind === "meeting") return <MeetingPage bid={bid} id={f.id} info={info} />;
            return <LeadPage bid={bid} id={f.id} info={info} />;
          }}
        </Loaded>
      )}
    </Loaded>
  );
}
