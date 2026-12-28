/** Support: what customers ask, the answers, the help articles behind them, and how it is going. */
import { useEffect } from "react";
import { HubPage, Loaded, Stat, Stats } from "@/components/kit";
import { EmptyState } from "@/components/ui";
import { recordPath } from "@/hubs/registry";
import { formatNumber, formatWait, sentence } from "@/lib/format";
import { useParams } from "@/lib/nav";
import { bpath, useApi, useBid } from "@/lib/queries";
import { ArticlePage, ArticlesTab } from "./articles";
import { tabPath } from "./links";
import { NumbersTab } from "./numbers";
import { QuestionPage } from "./question";
import { QuestionsTab } from "./questions";
import { SetupTab } from "./setup";
import type { Found, Numbers } from "./types";
import { Back, useGo } from "./words";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  return id ? <RecordPage bid={bid} id={id} /> : <Hub bid={bid} />;
}

function Hub({ bid }: { bid: string }) {
  const n = useApi<Numbers>(bpath(bid, "/ops/support"), { refetchInterval: 60_000 }).data;
  return (
    <HubPage
      title="Support"
      subtitle="Everything customers ask you, in one place, with the answers."
      tabs={[
        { id: "questions", label: "Questions", count: n?.open, render: () => <QuestionsTab bid={bid} /> },
        { id: "articles", label: "Help articles", render: () => <ArticlesTab bid={bid} /> },
        { id: "numbers", label: "How it's going", render: () => <NumbersTab bid={bid} n={n} /> },
        { id: "set-up", label: "Set-up", render: () => <SetupTab bid={bid} /> },
      ]}
    >
      <Stats>
        <Stat label="To answer" value={formatNumber(n?.open)} />
        <Stat
          label="Late"
          value={formatNumber(n?.late)}
          tone={n?.late ? "critical" : undefined}
          hint={n?.late ? "Past the time you promise" : undefined}
        />
        <Stat
          label="Usual first answer"
          value={n?.first_reply_minutes == null ? "—" : sentence(formatWait(n.first_reply_minutes))}
          hint={n?.first_reply_minutes == null ? undefined : `Over the last ${n.days} days`}
        />
        <Stat
          label="How happy they were"
          value={n?.happiness == null ? "—" : `${n.happiness.toFixed(1)} of 5`}
          hint={n?.rated ? `${formatNumber(n.rated)} said` : undefined}
        />
      </Stats>
    </HubPage>
  );
}

function To({ path }: { path: string }) {
  const go = useGo();
  // biome-ignore lint/correctness/useExhaustiveDependencies: go once, when the place is known
  useEffect(() => {
    go(path, true);
  }, [path]);
  return null;
}

/** A link carries only an id. Ask the server what it is, then show that thing. */
function RecordPage({ bid, id }: { bid: string; id: string }) {
  const found = useApi<Found>(bpath(bid, `/ops/lookup/${id}`));
  if (found.error) {
    return (
      <div>
        <Back bid={bid} tab="questions">
          Support
        </Back>
        <EmptyState
          title="This is no longer here"
          body="The link may be old, or it was removed. Everything else is where you left it."
        />
      </div>
    );
  }
  return (
    <Loaded query={found}>
      {(f) => {
        if (f.kind === "ticket") return <QuestionPage key={f.id} bid={bid} id={f.id} />;
        if (f.kind === "help_article") return <ArticlePage bid={bid} id={f.id} />;
        if (f.kind === "article_gap") return <To path={tabPath(bid, "articles")} />;
        return <To path={recordPath(bid, f.kind, f.id) ?? tabPath(bid)} />;
      }}
    </Loaded>
  );
}
