/** Every piece of work the AI thought about, newest first. Open one to read what happened, step by step. */
import { ScrollText } from "lucide-react";
import { DataTable, LoadedList } from "@/components/kit";
import { Card, EmptyState } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { bpath, useList } from "@/lib/queries";
import { aiCost, hubPath, Pill } from "./parts";
import type { Piece } from "./types";
import { pieceTitle, pieceWord } from "./words";

export function HappenedTab({ bid }: { bid: string }) {
  const list = useList<Piece>(bpath(bid, "/traces?limit=25"));
  const navigate = useNavigate();
  return (
    <>
      <p className="mb-4 max-w-2xl text-sm text-foreground/80">
        Each time the AI worked something out, what it read, did and asked you is kept. Open one to follow it from the
        start.
      </p>
      <LoadedList list={list} rows={6}>
        {(rows) => (
          <Card className="overflow-hidden">
            <DataTable
              label="What the AI did"
              rows={rows}
              rowKey={(r) => r.trace_id}
              onRowClick={(r) => navigate({ to: hubPath(bid, r.trace_id) as string })}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              columns={[
                { header: "What", cell: (r) => <span className="font-medium">{pieceTitle(r)}</span> },
                {
                  header: "When",
                  cell: (r) => <span className="text-foreground/80">{formatDateTime(r.started_at)}</span>,
                },
                { header: "Cost", cell: (r) => aiCost(r.cost_usd) ?? "Free", wide: true },
                { header: "", cell: (r) => (r.status ? <Pill word={pieceWord(r.status)} /> : null) },
              ]}
              empty={
                <EmptyState
                  icon={<ScrollText className="size-5" />}
                  title="Nothing yet"
                  body="The first time the AI works something out for you, it shows here."
                />
              }
            />
          </Card>
        )}
      </LoadedList>
    </>
  );
}
