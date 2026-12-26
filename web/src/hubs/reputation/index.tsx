/** Your name out there: what people say, press and talks, podcast and events, being found, ideas, the look, switches. */
import { HubPage } from "@/components/kit";
import { useParams } from "@/lib/nav";
import { gpath, useApi, useBid } from "@/lib/queries";
import { FoundTab } from "./found";
import { IdeasTab } from "./ideas";
import { LookTab } from "./look";
import { hub } from "./meta";
import { PressTab } from "./press";
import { RecordPage } from "./record";
import { ReviewsTab } from "./reviews";
import { ShowsTab } from "./shows";
import { SwitchesTab } from "./switches";
import type { ReviewNumbers } from "./types";

const TABS: Record<string, (p: { bid: string }) => React.ReactNode> = {
  reviews: ReviewsTab,
  press: PressTab,
  shows: ShowsTab,
  found: FoundTab,
  ideas: IdeasTab,
  look: LookTab,
  switches: SwitchesTab,
};

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  return id ? <RecordPage key={id} bid={bid} id={id} /> : <Hub bid={bid} />;
}

function Hub({ bid }: { bid: string }) {
  const need = useApi<{ numbers: ReviewNumbers }>(gpath(bid, "/reviews?show=need_you&limit=3"));
  return (
    <HubPage
      title={hub.title}
      subtitle="What people say about you, and how more of them get to know you. Nothing is published or sent without your yes."
      tabs={hub.tabs.map((t) => {
        const Tab = TABS[t.id] as (p: { bid: string }) => React.ReactNode;
        return {
          id: t.id,
          label: t.label,
          count: t.id === "reviews" ? need.data?.numbers.need_you || undefined : undefined,
          render: () => <Tab bid={bid} />,
        };
      })}
    />
  );
}
