/** Problems: what is wrong with what customers get, how bad it is, and the day to fix it by. */
import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { DataTable, Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState } from "@/components/ui";
import { formatDate, formatDay } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { useProblems } from "./data";
import { ItemForm } from "./item-form";
import { productRecord } from "./links";
import type { Problem } from "./types";
import { fixedWord, HowBadBadge, RowTitle, StageBadge, useGo } from "./words";

export function ProblemsTab({ bid }: { bid: string }) {
  const [adding, setAdding] = useState(false);
  const [showFixed, setShowFixed] = useState(false);
  const problems = useProblems(bid);
  const fixed = useApi<{ items: Problem[] }>(showFixed ? bpath(bid, "/product/bugs?show=fixed") : null);
  const go = useGo();
  const open = (p: Problem) => go(productRecord(bid, p.item_id));
  return (
    <>
      <Section
        title="To fix"
        subtitle="Soonest first. Each problem gets a date to fix it by from how bad it is; open one to change that."
        action={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Report a problem
          </Button>
        }
        flush
      >
        <Loaded query={problems}>
          {(data) => (
            <DataTable
              label="Problems to fix"
              rows={data.items}
              rowKey={(p) => p.item_id}
              onRowClick={open}
              empty={
                <EmptyState
                  icon={<ShieldCheck className="size-6" aria-hidden />}
                  title="Nothing to fix"
                  body="When a customer tells you something is wrong, it is listed here with a date to fix it by. You can add what you notice yourself."
                  action={
                    <Button variant="primary" onClick={() => setAdding(true)}>
                      Report a problem
                    </Button>
                  }
                />
              }
              columns={[
                {
                  header: "Problem",
                  cell: (p) => (
                    <RowTitle
                      title={p.title}
                      under={p.reported_at ? `Reported ${formatDate(p.reported_at)}` : undefined}
                    />
                  ),
                },
                { header: "How bad", cell: (p) => <HowBadBadge value={p.severity} /> },
                {
                  header: "Fix by",
                  className: "whitespace-nowrap",
                  cell: (p) => (
                    <span className="inline-flex flex-wrap items-center gap-2">
                      {formatDay(p.fix_by)}
                      {p.overdue ? <Badge tone="critical">Late</Badge> : null}
                    </span>
                  ),
                },
                { header: "Stage", cell: (p) => <StageBadge value={p.status} kind="bug" /> },
              ]}
            />
          )}
        </Loaded>
      </Section>
      {showFixed ? (
        <Section
          title="Fixed"
          subtitle="Latest first."
          action={
            <Button variant="ghost" onClick={() => setShowFixed(false)}>
              Hide
            </Button>
          }
          flush
        >
          <Loaded query={fixed} rows={2}>
            {(data) => (
              <DataTable
                label="Fixed problems"
                rows={data.items}
                rowKey={(p) => p.item_id}
                onRowClick={open}
                empty={
                  <EmptyState
                    title="Nothing fixed yet"
                    body="A problem moves here when you tell customers it is fixed, on the What's new tab."
                  />
                }
                columns={[
                  { header: "Problem", cell: (p) => <RowTitle title={p.title} /> },
                  { header: "How bad", cell: (p) => <HowBadBadge value={p.severity} /> },
                  {
                    header: "Fixed",
                    className: "whitespace-nowrap",
                    cell: (p) => (p.days_to_fix === null ? "—" : fixedWord(p.days_to_fix)),
                  },
                ]}
              />
            )}
          </Loaded>
        </Section>
      ) : (
        <Button variant="ghost" onClick={() => setShowFixed(true)}>
          Show what was fixed
        </Button>
      )}
      {adding ? <ItemForm bid={bid} problem onClose={() => setAdding(false)} /> : null}
    </>
  );
}
