/** Ideas and plans: one list of what to make, change or fix next, most wanted first. */
import { Lightbulb } from "lucide-react";
import { useState } from "react";
import { DataTable, LoadedList, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Segmented } from "@/components/ui";
import { OPEN_STAGES, useItems } from "./data";
import { ItemForm } from "./item-form";
import { productRecord } from "./links";
import { askedWord, kindWord, RowTitle, StageBadge, sizeWord, useGo } from "./words";

const VIEWS = [
  { value: "open", label: "To do", stages: OPEN_STAGES },
  { value: "idea", label: "Ideas", stages: "idea" },
  { value: "planned", label: "Planned", stages: "planned" },
  { value: "building", label: "In progress", stages: "building" },
  { value: "shipped", label: "Out now", stages: "shipped" },
  { value: "wont_do", label: "Not doing", stages: "wont_do" },
];
const EMPTY: Record<string, string> = {
  idea: "No ideas are waiting. Everything on the list is planned, in progress or finished.",
  planned: "Open an idea and choose “Plan it” to put it here.",
  building: "Open something planned and choose “Start on it” to put it here.",
  shipped: "When something is finished, tell customers on the What's new tab and it moves here.",
  wont_do: "Things you decide against are kept here, so you can change your mind.",
};

export function IdeasTab({ bid }: { bid: string }) {
  const [adding, setAdding] = useState(false);
  const [show, setShow] = useParam("show");
  const view = VIEWS.find((v) => v.value === show) ?? (VIEWS[0] as (typeof VIEWS)[number]);
  const items = useItems(bid, view.stages);
  const go = useGo();
  return (
    <>
      <Section
        title="Ideas and plans"
        subtitle="Most wanted first: how many customers asked, what they are worth to you, and how big the job is."
        action={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Add an idea
          </Button>
        }
        flush
      >
        <div className="overflow-x-auto px-5 pb-3 [scrollbar-width:none]">
          <Segmented
            size="sm"
            className="whitespace-nowrap"
            value={view.value}
            onChange={(v) => setShow(v === "open" ? null : v)}
            options={VIEWS}
          />
        </div>
        <LoadedList list={items}>
          {(rows) => (
            <DataTable
              label="Ideas and plans"
              rows={rows}
              rowKey={(i) => i.id}
              onRowClick={(i) => go(productRecord(bid, i.id))}
              hasMore={items.hasMore}
              onMore={items.more}
              loadingMore={items.loadingMore}
              empty={
                view.value === "open" ? (
                  <EmptyState
                    icon={<Lightbulb className="size-6" aria-hidden />}
                    title="Nothing on the list yet"
                    body="When a customer asks for something new or reports a problem, it shows up here by itself, with how many people asked. You can add your own ideas too."
                    action={
                      <Button variant="primary" onClick={() => setAdding(true)}>
                        Add an idea
                      </Button>
                    }
                  />
                ) : (
                  <EmptyState title="Nothing here" body={EMPTY[view.value]} />
                )
              }
              columns={[
                {
                  header: "What",
                  cell: (i) => (
                    <RowTitle
                      title={i.title}
                      under={i.spec_status === "ready" ? `${kindWord(i.kind)} · Written up` : kindWord(i.kind)}
                    />
                  ),
                },
                { header: "Asked by", className: "whitespace-nowrap", cell: (i) => askedWord(i.requesters) },
                { header: "Size of the job", className: "whitespace-nowrap", cell: (i) => sizeWord(i.effort) },
                {
                  header: "Stage",
                  cell: (i) => (
                    <span className="inline-flex flex-wrap gap-1">
                      <StageBadge value={i.status} kind={i.kind} />
                      {i.spec_status === "drafting" ? <Badge>Being written up</Badge> : null}
                    </span>
                  ),
                },
              ]}
            />
          )}
        </LoadedList>
      </Section>
      {adding ? <ItemForm bid={bid} onClose={() => setAdding(false)} /> : null}
    </>
  );
}
