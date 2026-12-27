/** The Jobs tab: every job, how far along it is and what comes next. */
import { Briefcase } from "lucide-react";
import { DataTable, Loaded, Section, useParam } from "@/components/kit";
import { Button, EmptyState, Segmented } from "@/components/ui";
import { bpath, useList } from "@/lib/queries";
import { listQuery } from "./data";
import { dealsPath, workRecord } from "./links";
import type { Job } from "./types";
import { Bar, day, JobBadge, today, useGo } from "./words";

const SHOW = {
  open: { label: "Under way", query: "" },
  done: { label: "Finished", query: "?status=done" },
  all: { label: "All", query: "?status=active,on_hold,done" },
} as const;
type Show = keyof typeof SHOW;

export function stepsDone(job: Job): number {
  return job.tasks.filter((t) => t.status === "done").length;
}

export function JobsTab({ bid }: { bid: string }) {
  const [param, setParam] = useParam("show");
  const show: Show = param === "done" || param === "all" ? param : "open";
  const jobs = useList<Job>(bpath(bid, `/ops/projects${SHOW[show].query}`));
  const go = useGo();
  const now = today();
  const toDeals = dealsPath(bid);
  return (
    <Section
      title="Jobs"
      subtitle="A job starts by itself when a deal is won. Open one to tick its steps, log time and see its profit."
      flush
      action={
        <Segmented
          value={show}
          onChange={(v) => setParam(v === "open" ? null : v)}
          options={(Object.keys(SHOW) as Show[]).map((k) => ({ value: k, label: SHOW[k].label }))}
        />
      }
    >
      <Loaded query={listQuery(jobs)}>
        {(rows) => (
          <DataTable
            label="Jobs"
            rows={rows}
            rowKey={(j) => j.id}
            onRowClick={(j) => go(workRecord(bid, j.id))}
            hasMore={jobs.hasMore}
            onMore={jobs.more}
            loadingMore={jobs.loadingMore}
            empty={
              show === "done" ? (
                <EmptyState title="Nothing finished yet" body="A job moves here when its last step is marked done." />
              ) : (
                <EmptyState
                  icon={<Briefcase className="size-6" />}
                  title="No jobs yet"
                  body="A job starts by itself when you mark a deal as won: its steps, a kickoff call and a plan to get the customer started."
                  action={
                    <Button variant="primary" onClick={() => go(toDeals)}>
                      Go to your deals
                    </Button>
                  }
                />
              )
            }
            columns={[
              {
                header: "Job",
                cell: (j) => (
                  <span className="block min-w-0">
                    <span className="block font-medium">{j.name}</span>
                    {j.customer_name ? (
                      <span className="block text-[13px] text-muted-foreground">{j.customer_name}</span>
                    ) : null}
                  </span>
                ),
              },
              {
                header: "Status",
                cell: (j) => (
                  <span className="inline-flex flex-col items-start gap-1">
                    <JobBadge value={j.status} />
                    {j.status === "on_hold" && j.hold_reason ? (
                      <span className="max-w-56 text-xs text-muted-foreground">{j.hold_reason}</span>
                    ) : null}
                  </span>
                ),
              },
              {
                header: "Steps",
                cell: (j) => (
                  <span className="inline-block w-36 align-middle">
                    <span className="mb-1 block text-[13px] text-foreground/80">
                      {stepsDone(j)} of {j.tasks.length} done
                    </span>
                    <Bar value={stepsDone(j)} of={j.tasks.length} />
                  </span>
                ),
              },
              {
                header: "Next step",
                wide: true,
                cell: (j) => {
                  const next = j.tasks.find((t) => t.status !== "done");
                  if (!next) return <span className="text-muted-foreground">All done</span>;
                  const late = !!next.due_on && next.due_on < now && j.status !== "done";
                  return (
                    <span className="block">
                      <span className="block">{next.title}</span>
                      {next.due_on ? (
                        <span className={late ? "text-[13px] text-destructive" : "text-[13px] text-muted-foreground"}>
                          {late ? `Late: was due ${day(next.due_on)}` : `Due ${day(next.due_on)}`}
                        </span>
                      ) : null}
                    </span>
                  );
                },
              },
              { header: "Due", align: "right", className: "whitespace-nowrap", cell: (j) => day(j.due_on) },
            ]}
          />
        )}
      </Loaded>
    </Section>
  );
}
