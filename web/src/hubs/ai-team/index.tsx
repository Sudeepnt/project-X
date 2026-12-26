/** The AI people who work for the business: who they are, what each did, and how much each may do alone. */
import type { ReactNode } from "react";
import { HubPage } from "@/components/kit";
import { areaPath } from "@/hubs/registry";
import { useParams } from "@/lib/nav";
import { useBid } from "@/lib/queries";
import { CheckTab } from "./check";
import { CorrectionsTab } from "./corrections";
import { DepartmentPage } from "./department";
import { FinishTab } from "./finish";
import { HappenedTab } from "./happened";
import { LearnedTab } from "./learned";
import { hub } from "./meta";
import { Go } from "./parts";
import { SkillPage } from "./skill";
import { StoryPage } from "./story";
import { TeamTab } from "./team";
import { TrialTab } from "./trial";
import { TurnsTab } from "./turns";
import { WaysTab } from "./ways";

const ID = /^[0-9a-f]{8}-/i;
const TABS: Record<string, (bid: string) => ReactNode> = {
  team: (bid) => <TeamTab bid={bid} />,
  trial: (bid) => <TrialTab bid={bid} />,
  check: (bid) => <CheckTab bid={bid} />,
  corrections: (bid) => <CorrectionsTab bid={bid} />,
  learned: (bid) => <LearnedTab bid={bid} />,
  finish: (bid) => <FinishTab bid={bid} />,
  happened: (bid) => <HappenedTab bid={bid} />,
  turns: (bid) => <TurnsTab bid={bid} />,
  ways: (bid) => <WaysTab bid={bid} />,
};

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  // One address opens three kinds of page: a piece of work (an id), a skill ("finance.billing"), a department.
  if (id && ID.test(id)) return <StoryPage key={id} bid={bid} id={id} />;
  if (id?.includes(".")) return <SkillPage key={id} bid={bid} skill={id} />;
  if (id) return <DepartmentPage key={id} bid={bid} module={id} />;
  return (
    <HubPage
      title={hub.title}
      subtitle={
        <>
          Each department has an AI head and a set of skills. They prepare the work; you decide how much they may do
          alone. To set it for one kind of work at a time, open{" "}
          <Go to={areaPath(bid, "settings")} search={{ tab: "autonomy" }}>
            Autonomy & limits
          </Go>
          .
        </>
      }
      tabs={hub.tabs.map((t) => ({ id: t.id, label: t.label, render: () => TABS[t.id]?.(bid) }))}
    />
  );
}
