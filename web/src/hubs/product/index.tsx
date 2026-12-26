/** Product: what the business makes next, what needs fixing, what went out, and whether it is all working. */
import { useEffect } from "react";
import { HubPage, Loaded, Stat, Stats } from "@/components/kit";
import { EmptyState } from "@/components/ui";
import { formatNumber } from "@/lib/format";
import { useParams } from "@/lib/nav";
import { bpath, useApi, useBid } from "@/lib/queries";
import { useCockpit, useMonitors, useProblems } from "./data";
import { IdeasTab } from "./ideas";
import { ItemPage } from "./item";
import { productPath } from "./links";
import { MistakePage } from "./mistake";
import { MistakesTab } from "./mistakes";
import { MonitorsTab } from "./monitors";
import { ProblemsTab } from "./problems";
import { ReleasesTab } from "./releases";
import type { Found } from "./types";
import { UsageTab } from "./usage";
import { Back, useGo } from "./words";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  return id ? <RecordPage key={id} bid={bid} id={id} /> : <Hub bid={bid} />;
}

function Hub({ bid }: { bid: string }) {
  const numbers = useCockpit(bid).data?.numbers;
  const problems = useProblems(bid).data?.items;
  const watched = useMonitors(bid).data?.items;
  const open = useApi<{ open_count?: number }>(bpath(bid, "/incidents?status=open&limit=1")).data?.open_count;
  const late = problems?.filter((p) => p.overdue).length ?? 0;
  const down = watched?.filter((m) => m.status === "down").length ?? 0;
  return (
    <HubPage
      title="Product"
      subtitle="What you make or do for customers: ideas for it, problems with it, what's new, and whether it is working."
      tabs={[
        { id: "ideas", label: "Ideas and plans", render: () => <IdeasTab bid={bid} /> },
        { id: "problems", label: "Problems", count: late, render: () => <ProblemsTab bid={bid} /> },
        { id: "releases", label: "What's new", render: () => <ReleasesTab bid={bid} /> },
        { id: "monitors", label: "Is it up?", count: down, render: () => <MonitorsTab bid={bid} /> },
        { id: "usage", label: "Who uses it", render: () => <UsageTab bid={bid} /> },
        { id: "mistakes", label: "Mistakes", render: () => <MistakesTab bid={bid} /> },
      ]}
    >
      <Stats>
        <Stat label="On the list" value={formatNumber(numbers?.open_items)} hint="Ideas, plans and problems" />
        <Stat
          label="Problems to fix"
          value={formatNumber(problems?.length)}
          tone={late > 0 ? "critical" : undefined}
          hint={late > 0 ? `Past their date: ${formatNumber(late)}` : undefined}
        />
        <Stat
          label="Addresses down"
          value={formatNumber(down)}
          tone={down > 0 ? "critical" : undefined}
          hint={watched ? `Watched: ${formatNumber(watched.length)}` : undefined}
        />
        <Stat label="Mistakes to close" value={formatNumber(open)} hint="Across the whole business" />
      </Stats>
    </HubPage>
  );
}

const TAB_FOR: Record<string, string> = { release: "releases", monitor: "monitors" };

function ToTab({ bid, tab }: { bid: string; tab: string }) {
  const go = useGo();
  // biome-ignore lint/correctness/useExhaustiveDependencies: go once, when the kind is known
  useEffect(() => {
    go(productPath(bid, tab), true);
  }, [bid, tab]);
  return null;
}

/** A link carries only an id. Ask the server what it is, then show that thing. */
function RecordPage({ bid, id }: { bid: string; id: string }) {
  const found = useApi<Found>(bpath(bid, `/product/lookup/${encodeURIComponent(id)}`));
  if (found.error && !found.data) {
    return (
      <div>
        <Back bid={bid} tab="ideas">
          Product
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
        if (f.kind === "product_item") return <ItemPage bid={bid} id={f.id} />;
        if (f.kind === "incident") return <MistakePage bid={bid} id={f.id} />;
        return <ToTab bid={bid} tab={TAB_FOR[f.kind] ?? "ideas"} />;
      }}
    </Loaded>
  );
}
