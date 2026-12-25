/** Work and support: the jobs being delivered, customers' questions, suppliers, the team's time. */
import { useEffect } from "react";
import { HubPage, Loaded, Stat, Stats } from "@/components/kit";
import { EmptyState } from "@/components/ui";
import { formatNumber } from "@/lib/format";
import { useParams } from "@/lib/nav";
import { bpath, useApi, useBid } from "@/lib/queries";
import { ArticlePage, ArticlesTab } from "./articles";
import { CustomersTab } from "./customers";
import { useCockpit } from "./data";
import { JobPage } from "./job";
import { JobsTab } from "./jobs";
import { workPath } from "./links";
import { QuestionPage } from "./question";
import { QuestionsTab } from "./questions";
import { SettingsTab } from "./settings";
import { OrderPage, SuppliersTab } from "./suppliers";
import { TimeTab } from "./time";
import type { Found } from "./types";
import { Back, useGo } from "./words";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  return id ? <RecordPage bid={bid} id={id} /> : <Hub bid={bid} />;
}

function Hub({ bid }: { bid: string }) {
  const n = useCockpit(bid).data?.numbers;
  const late = n?.tickets_past_sla ?? 0;
  const overdue = n?.overdue_tasks ?? 0;
  return (
    <HubPage
      title="Work and support"
      subtitle="The jobs you are delivering, the questions customers ask, your suppliers and your team's time."
      tabs={[
        { id: "jobs", label: "Jobs", count: overdue, render: () => <JobsTab bid={bid} /> },
        { id: "questions", label: "Questions", count: late, render: () => <QuestionsTab bid={bid} /> },
        { id: "articles", label: "Help articles", render: () => <ArticlesTab bid={bid} /> },
        { id: "customers", label: "Customers", render: () => <CustomersTab bid={bid} /> },
        { id: "time", label: "Team time", render: () => <TimeTab bid={bid} /> },
        { id: "suppliers", label: "Suppliers", render: () => <SuppliersTab bid={bid} /> },
        { id: "settings", label: "How we deliver", render: () => <SettingsTab bid={bid} /> },
      ]}
    >
      <Stats>
        <Stat label="Questions to answer" value={formatNumber(n?.open_tickets)} />
        <Stat
          label="Replies that are late"
          value={formatNumber(n?.tickets_past_sla)}
          tone={late > 0 ? "critical" : undefined}
          hint={late > 0 ? "Past the time you promise to reply by" : undefined}
        />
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

/** Kinds that have no page of their own: they live on a tab. */
const TAB_FOR: Record<string, string> = {
  vendor: "suppliers",
  customer_onboarding: "customers",
  article_gap: "articles",
};

function ToTab({ bid, tab }: { bid: string; tab: string }) {
  const go = useGo();
  // biome-ignore lint/correctness/useExhaustiveDependencies: go once, when the kind is known
  useEffect(() => {
    go(workPath(bid, tab), true);
  }, [bid, tab]);
  return null;
}

/** A link carries only an id. Ask the server what it is, then show that thing. */
function RecordPage({ bid, id }: { bid: string; id: string }) {
  const found = useApi<Found>(bpath(bid, `/ops/lookup/${id}`));
  if (found.error) {
    return (
      <div>
        <Back bid={bid} tab="jobs">
          Work and support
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
        if (f.kind === "ticket") return <QuestionPage bid={bid} id={f.id} />;
        if (f.kind === "help_article") return <ArticlePage bid={bid} id={f.id} />;
        if (f.kind === "purchase_order") return <OrderPage bid={bid} id={f.id} />;
        return <ToTab bid={bid} tab={TAB_FOR[f.kind] ?? "jobs"} />;
      }}
    </Loaded>
  );
}
