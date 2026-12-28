import { useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { CheckCircle2, UsersRound } from "lucide-react";
import { useState } from "react";
import { FirstCard } from "@/cockpit/First";
import { DecisionList } from "@/components/decision";
import { SendAll, TEAM, useLooking } from "@/components/review";
import { Button, Card, EmptyState, PageHeader, Segmented } from "@/components/ui";
import { WhoReviews } from "@/components/who-reviews";
import { BRAND } from "@/lib/brand";
import { formatNumber } from "@/lib/format";
import { bpath, useApi, useBid, useList, useSees } from "@/lib/queries";
import type { Decision } from "@/lib/types";
import { LoadError, Loading } from "./system";

type Filter = "pending" | "approval" | "manual_task" | "projectx" | "history";
const ASKS: Record<Filter, string> = {
  pending: "?status=pending&who=you&limit=50",
  approval: "?status=pending&who=you&kind=approval&limit=50",
  manual_task: "?status=pending&who=you&kind=manual_task&limit=50",
  projectx: "?status=pending&who=projectx&limit=50",
  history: "?status=closed&limit=50",
};
const EMPTY: Record<Filter, [string, string]> = {
  pending: ["You're all caught up", "New decisions appear here and on your home."],
  approval: ["You're all caught up", "New decisions appear here and on your home."],
  manual_task: ["Nothing to do by hand", "Tasks only you can do appear here."],
  projectx: [`Nothing is with the ${TEAM}`, "Send anything that waits, in one press. You see here who has it."],
  history: ["No history yet", "What you answered shows here."],
};

export function Decisions() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  const navigate = useNavigate();
  const { show } = useSearch({ strict: false }) as { show?: Filter };
  const filter: Filter = show && show in ASKS ? show : "pending";
  const search = (f: Filter) => (f === "pending" ? {} : { show: f }) as never;
  const setFilter = (f: Filter) => navigate({ to: `/b/${bid}/decisions` as string, search: search(f) });
  const [choosing, setChoosing] = useState(false);
  const whole = useSees(bid);
  const count = useApi<{ pending: number; with_projectx: number }>(bpath(bid, "/decisions/count")).data;
  const {
    rows: items,
    error,
    refetch,
    hasMore,
    more,
    loadingMore,
  } = useList<Decision>(bpath(bid, `/decisions${ASKS[filter]}`), "items", {
    refetchInterval: 30_000,
  });
  // A link to one card always shows that card, even when it is answered already or far down the list.
  const elsewhere = !!id && !!items && !items.some((d) => d.id === id);
  const one = useApi<Decision>(elsewhere ? bpath(bid, `/decisions/${id}`) : null);
  const open = (did: string | null) =>
    navigate({ to: did ? `/b/${bid}/decisions/${did}` : `/b/${bid}/decisions`, search: search(filter) });

  // The first one stands open: its words, its yes, and the two ways to hand it over.
  const looking = useLooking(bid);
  const first = filter === "pending" && !id && !looking ? items?.[0] : undefined;

  return (
    <div>
      <PageHeader
        title="Waiting for you"
        subtitle="Everything the system wants to do that needs your yes. Nothing public, costly or irreversible happens without it."
        actions={
          whole ? (
            <Button icon={<UsersRound className="size-4" />} onClick={() => setChoosing(true)}>
              Who reviews what
            </Button>
          ) : null
        }
      />
      <Segmented
        className="mb-4"
        value={filter}
        onChange={setFilter}
        options={[
          { value: "pending", label: "Waiting" },
          { value: "approval", label: "Approvals" },
          { value: "manual_task", label: "Tasks" },
          {
            value: "projectx",
            label: `With ${BRAND.name}${count?.with_projectx ? ` ${formatNumber(count.with_projectx)}` : ""}`,
          },
          { value: "history", label: "History" },
        ]}
      />
      <WhoReviews bid={bid} open={choosing} onClose={() => setChoosing(false)} />
      {elsewhere && one.data ? (
        <Card className="mb-5 overflow-clip">
          <DecisionList bid={bid} items={[one.data]} openId={one.data.id} onToggle={open} />
        </Card>
      ) : elsewhere && one.error ? (
        <p role="status" className="mb-5 text-sm text-foreground/80">
          That card is not here any more. Everything that waits for you is below.
        </p>
      ) : null}
      {error ? (
        <LoadError error={error} retry={refetch} />
      ) : !items ? (
        <Loading />
      ) : (
        <Card className="overflow-clip">
          {items.length && !["projectx", "history"].includes(filter) ? <SendAll bid={bid} /> : null}
          {first ? (
            <div className="pt-3 pb-1">
              <FirstCard key={first.id} bid={bid} d={first} onOpen={() => open(first.id)} />
            </div>
          ) : null}
          {items.length ? (
            <DecisionList bid={bid} items={first ? items.slice(1) : items} openId={id ?? null} onToggle={open} />
          ) : (
            <EmptyState icon={<CheckCircle2 className="size-6" />} title={EMPTY[filter][0]} body={EMPTY[filter][1]} />
          )}
          {hasMore ? (
            <div className="p-4 text-center hairline-t">
              <Button variant="ghost" onClick={() => more()} loading={loadingMore}>
                Show more
              </Button>
            </div>
          ) : null}
        </Card>
      )}
    </div>
  );
}
