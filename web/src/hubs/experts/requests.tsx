/** Everything asked of a licensed person, with what waits for the founder first. */

import { GraduationCap } from "lucide-react";
import { useState } from "react";
import { DataTable, LoadedList, Section, useParam } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, Segmented } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { formatDate, formatDateTime } from "@/lib/format";
import { bpath, useList } from "@/lib/queries";
import { AskSheet } from "./ask";
import { Go, Note, ownRecord, Pill, useGo } from "./parts";
import type { ExpertRequest } from "./types";
import { howWord, kindWord, requestWord } from "./words";

const SHOW = {
  open: "open,quoted,accepted,returned",
  done: "signed_off,filed,ended,cancelled",
  all: "",
} as const;
type Show = keyof typeof SHOW;

export function RequestsTab({ bid }: { bid: string }) {
  const [show, setShow] = useState<Show>("open");
  const [ask, setAsk] = useParam("ask");
  const [decision, setDecision] = useParam("decision");
  const go = useGo();
  const list = useList<ExpertRequest>(
    bpath(bid, `/desk/requests${SHOW[show] ? `?status=${encodeURIComponent(SHOW[show])}` : ""}`),
  );
  const asking = !!ask || !!decision;
  const start = (
    <Button variant="primary" onClick={() => setAsk("new")}>
      Ask an expert
    </Button>
  );
  return (
    <>
      <Section
        title="What you asked"
        subtitle="Someone licensed in your country takes it when they are free. Nothing starts until you accept their price."
        flush
        action={start}
      >
        <div className="px-5 pb-3">
          <Segmented
            size="sm"
            value={show}
            onChange={setShow}
            options={[
              { value: "open", label: "Open" },
              { value: "done", label: "Finished" },
              { value: "all", label: "All" },
            ]}
          />
        </div>
        <LoadedList list={list}>
          {(rows) => (
            <DataTable
              label="Requests to experts"
              rows={rows}
              rowKey={(r) => r.id}
              under={(r) =>
                r.status === "returned" && r.decision_id ? <CardHere bid={bid} id={r.decision_id} /> : null
              }
              onRowClick={(r) => go(ownRecord(bid, r.id))}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                <EmptyState
                  icon={<GraduationCap className="size-6" />}
                  title={show === "done" ? "Nothing finished yet" : "You haven't asked anyone yet"}
                  body={
                    show === "done"
                      ? "What an expert has signed for you is kept here."
                      : "Some things need an accountant, a lawyer or another licensed person. Ask here and their answer, price and signature stay together."
                  }
                  action={show === "done" ? undefined : start}
                />
              }
              columns={[
                {
                  header: "Request",
                  cell: (r) => (
                    <span className="block max-w-md min-w-0">
                      <span className="block font-medium">{r.title}</span>
                      <span className="block text-[13px] text-muted-foreground">{howWord(r)}</span>
                    </span>
                  ),
                },
                {
                  header: "Who",
                  cell: (r) => (r.professional ? `${r.professional}, ${kindWord(r.kind)}` : kindWord(r.kind)),
                },
                { header: "Status", cell: (r) => <Pill word={requestWord(r.status)} /> },
                {
                  header: "When",
                  className: "whitespace-nowrap",
                  cell: (r) =>
                    r.status === "accepted" && r.respond_by
                      ? `Answer by ${formatDateTime(r.respond_by)}`
                      : `Asked ${formatDate(r.created_at)}`,
                },
              ]}
            />
          )}
        </LoadedList>
      </Section>
      <Note>
        Need a pair of hands and not a licence? <Go to={areaPath(bid, "help")}>People who help</Go> does everyday work
        for you. To buy from another business, look in <Go to={areaPath(bid, "village", "find")}>the village</Go>.
      </Note>
      {asking ? (
        <AskSheet
          bid={bid}
          decision={decision}
          onClose={() => {
            if (ask) setAsk(null);
            if (decision) setDecision(null);
          }}
        />
      ) : null}
    </>
  );
}
