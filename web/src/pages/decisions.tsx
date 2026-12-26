import { useNavigate, useParams } from "@tanstack/react-router";
import { CheckCircle2 } from "lucide-react";
import { useState } from "react";
import { DecisionList } from "@/components/decision";
import { Button, Card, EmptyState, PageHeader, Segmented, StatusBadge } from "@/components/ui";
import { bpath, useBid, useList } from "@/lib/queries";
import type { Decision } from "@/lib/types";
import { LoadError, Loading } from "./system";

type Filter = "pending" | "approval" | "manual_task" | "history";

export function Decisions() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  const navigate = useNavigate();
  const [filter, setFilter] = useState<Filter>("pending");
  const query =
    filter === "history"
      ? "?status=closed&limit=50"
      : filter === "pending"
        ? "?status=pending&limit=50"
        : `?status=pending&kind=${filter}&limit=50`;
  const {
    rows: items,
    error,
    refetch,
    hasMore,
    more,
    loadingMore,
  } = useList<Decision>(bpath(bid, `/decisions${query}`), "items", {
    refetchInterval: 30_000,
  });
  const open = (did: string | null) => navigate({ to: did ? `/b/${bid}/decisions/${did}` : `/b/${bid}/decisions` });

  return (
    <div>
      <PageHeader
        title="Waiting for you"
        subtitle="Everything the system wants to do that needs your yes. Nothing public, costly or irreversible happens without it."
        actions={
          <Segmented
            value={filter}
            onChange={setFilter}
            options={[
              { value: "pending", label: "Waiting" },
              { value: "approval", label: "Approvals" },
              { value: "manual_task", label: "Tasks" },
              { value: "history", label: "History" },
            ]}
          />
        }
      />
      {error ? (
        <LoadError error={error} retry={refetch} />
      ) : !items ? (
        <Loading />
      ) : (
        <Card className="overflow-hidden">
          {items?.length ? (
            <DecisionList
              bid={bid}
              items={items}
              openId={id ?? null}
              onToggle={open}
              trailing={(d) =>
                filter === "history" ? (
                  <span className="pointer-events-none absolute top-4 right-12">
                    <StatusBadge status={d.status} />
                  </span>
                ) : null
              }
            />
          ) : (
            <EmptyState
              icon={<CheckCircle2 className="size-6" />}
              title={filter === "history" ? "No history yet" : "You're all caught up"}
              body="New decisions appear here and on your home."
            />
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
