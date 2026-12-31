/** Tools and extras: connections, jobs on websites, extra skills, public pages, moving in, and how this place is set up. */
import { useEffect } from "react";
import { HubPage } from "@/components/kit";
import { Button, EmptyState, Skeleton } from "@/components/ui";
import { useNavigate, useParams } from "@/lib/nav";
import { bpath, useApi, useBid } from "@/lib/queries";
import { ConnectionsTab } from "./connections";
import { hub } from "./meta";
import { MovingTab } from "./moving";
import { extrasPath } from "./parts";
import { PlaceTab } from "./place";
import { PracticeTab } from "./practice";
import { ProgramsTab } from "./programs";
import { PublicTab } from "./public-pages";
import { SkillsTab } from "./skills";
import type { Import, Install, Run } from "./types";
import { WaysTab } from "./ways";
import { WebTasksTab } from "./web-tasks";

/** /b/<business>/extras/<id>: a job that ran, a skill in use or a file brought in. The two short lists are looked at first. */
function ById({ bid, id }: { bid: string; id: string }) {
  const navigate = useNavigate();
  const installs = useApi<{ items: Install[] }>(bpath(bid, "/marketplace/installs"));
  const files = useApi<{ items: Import[] }>(bpath(bid, "/onboarding/import"));
  const skill = installs.data?.items.find((i) => i.id === id);
  const file = files.data?.items.find((i) => i.id === id);
  const looked = (!!installs.data || !!installs.error) && (!!files.data || !!files.error);
  const run = useApi<Run>(looked && !skill && !file ? bpath(bid, `/browser/runs/${id}`) : null);
  const found = skill
    ? { tab: "skills", skill: skill.listing_id }
    : file
      ? { tab: "moving", open: id }
      : run.data
        ? { tab: "web-tasks", open: id }
        : null;
  const target = found ? JSON.stringify(found) : null;
  useEffect(() => {
    if (target) navigate({ to: extrasPath(bid) as string, search: JSON.parse(target) as never, replace: true });
  }, [target, bid, navigate]);
  if (run.error)
    return (
      <EmptyState
        title="This isn't here"
        body="It may have been removed, or you may not be allowed to see it."
        action={
          <Button variant="primary" onClick={() => navigate({ to: extrasPath(bid) as string })}>
            Go to Tools and extras
          </Button>
        }
      />
    );
  return (
    <div className="space-y-3" aria-busy>
      <Skeleton className="h-10 w-64" />
      <Skeleton className="h-40" />
    </div>
  );
}

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  if (id) return <ById bid={bid} id={id} />;
  return (
    <HubPage
      title={hub.title}
      subtitle="What this is connected to, what else it can do for you, and how it is set up."
      tabs={[
        { id: "connections", label: "Connections", render: () => <ConnectionsTab bid={bid} /> },
        { id: "web-tasks", label: "Jobs on websites", render: () => <WebTasksTab bid={bid} /> },
        { id: "skills", label: "Extra skills", render: () => <SkillsTab bid={bid} /> },
        { id: "programs", label: "Your own programs", render: () => <ProgramsTab bid={bid} /> },
        { id: "public", label: "Public pages", render: () => <PublicTab bid={bid} /> },
        { id: "moving", label: "Moving in", render: () => <MovingTab bid={bid} /> },
        { id: "ways", label: "Free or paid", render: () => <WaysTab bid={bid} /> },
        { id: "practice", label: "Practice mode", render: () => <PracticeTab bid={bid} /> },
        { id: "place", label: "Money, dates and region", render: () => <PlaceTab bid={bid} /> },
      ]}
    />
  );
}
