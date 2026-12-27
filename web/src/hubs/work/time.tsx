/** Team time: who is free this week, what is planned for each person, and the time that was logged. */
import { ChevronLeft, ChevronRight, Users } from "lucide-react";
import { useState } from "react";
import { DataTable, Loaded, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState } from "@/components/ui";
import { bpath, useApi, useList } from "@/lib/queries";
import { listQuery } from "./data";
import { LogTimeSheet, PlanSheet } from "./forms";
import { timeColumns } from "./job";
import type { Capacity, Person, TimeEntry } from "./types";
import { Bar, day, hours, shiftDay } from "./words";

export function TimeTab({ bid }: { bid: string }) {
  const [week, setWeek] = useParam("week");
  const valid = week && /^\d{4}-\d{2}-\d{2}$/.test(week) ? week : undefined;
  const capacity = useApi<Capacity>(bpath(bid, `/ops/capacity${valid ? `?week=${valid}` : ""}`));
  const entries = useList<TimeEntry>(bpath(bid, "/ops/time"));
  const [plan, setPlan] = useState<{ employeeId?: string; jobId?: string } | null>(null);
  const [logging, setLogging] = useState(false);
  const monday = capacity.data?.week;
  return (
    <>
      <Section
        title={monday ? `Week of ${day(monday)}` : "This week"}
        subtitle="Each person's hours for the week, less approved time off, against what is planned for them."
        flush
        action={
          <Button variant="primary" disabled={!capacity.data?.people.length} onClick={() => setPlan({})}>
            Plan hours
          </Button>
        }
      >
        <div className="flex items-center gap-1 px-5 pb-3">
          <Button
            size="icon"
            variant="secondary"
            aria-label="The week before"
            disabled={!monday}
            onClick={() => monday && setWeek(shiftDay(monday, -7))}
          >
            <ChevronLeft className="size-4 rtl:rotate-180" />
          </Button>
          <Button
            size="icon"
            variant="secondary"
            aria-label="The week after"
            disabled={!monday}
            onClick={() => monday && setWeek(shiftDay(monday, 7))}
          >
            <ChevronRight className="size-4 rtl:rotate-180" />
          </Button>
          <Button variant="ghost" disabled={!valid} onClick={() => setWeek(null)}>
            This week
          </Button>
        </div>
        <Loaded query={capacity}>
          {(c) =>
            c.people.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {c.people.map((p) => (
                  <PersonRow
                    key={p.employee_id}
                    person={p}
                    onPlan={(jobId) => setPlan({ employeeId: p.employee_id, jobId })}
                  />
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<Users className="size-6" />}
                title="No team members yet"
                body="Once people are added to your team, their week shows here and you can plan their hours on each job."
              />
            )
          }
        </Loaded>
      </Section>

      <Section
        title="Time logged"
        subtitle="The newest first, across all jobs."
        flush
        action={<Button onClick={() => setLogging(true)}>Log time</Button>}
      >
        <Loaded query={listQuery(entries)} rows={2}>
          {(rows) => (
            <DataTable
              label="Time logged"
              rows={rows}
              rowKey={(t) => t.id}
              hasMore={entries.hasMore}
              onMore={entries.more}
              loadingMore={entries.loadingMore}
              empty={
                <EmptyState
                  title="No time logged yet"
                  body="Log the hours worked on each job. They become the job's cost of time."
                  action={
                    <Button variant="primary" onClick={() => setLogging(true)}>
                      Log time
                    </Button>
                  }
                />
              }
              columns={timeColumns(true)}
            />
          )}
        </Loaded>
      </Section>

      {plan && capacity.data ? (
        <PlanSheet
          bid={bid}
          people={capacity.data.people}
          week={capacity.data.week}
          start={plan}
          onClose={() => setPlan(null)}
        />
      ) : null}
      {logging ? <LogTimeSheet bid={bid} onClose={() => setLogging(false)} /> : null}
    </>
  );
}

function PersonRow({ person: p, onPlan }: { person: Person; onPlan: (jobId?: string) => void }) {
  return (
    <li className="flex flex-wrap items-start gap-x-6 gap-y-3 px-5 py-4">
      <div className="min-w-0 flex-1 basis-56">
        <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
          {p.name}
          {p.overbooked ? <Badge tone="critical">Overbooked</Badge> : null}
        </p>
        <p className={p.overbooked ? "text-[13px] text-destructive" : "text-[13px] text-muted-foreground"}>
          {p.overbooked
            ? `${hours(-p.free_hours)} more planned than they have`
            : p.planned_hours
              ? `${hours(p.free_hours)} still free`
              : `Nothing planned: ${hours(p.free_hours)} free`}
        </p>
        {p.plans?.length ? (
          <ul className="mt-2 space-y-1">
            {p.plans.map((plan) => (
              <li key={plan.project_id} className="flex flex-wrap items-center gap-x-2 text-[13px] text-foreground/80">
                <span className="min-w-0">{plan.project_name ?? "A job that is no longer listed"}</span>
                <span className="tabular text-muted-foreground">{hours(plan.hours)}</span>
                <button
                  type="button"
                  className="font-medium text-link hover:underline"
                  onClick={() => onPlan(plan.project_id)}
                  aria-label={`Change the hours planned for ${p.name} on ${plan.project_name ?? "this job"}`}
                >
                  Change
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      <div className="w-full max-w-64 sm:w-64">
        <p className="mb-1 text-[13px] text-foreground/80">
          {hours(p.planned_hours)} planned of {hours(p.available_hours)}
        </p>
        <Bar value={p.planned_hours} of={p.available_hours} over={p.overbooked} />
      </div>
      <Button size="sm" onClick={() => onPlan()} aria-label={`Plan hours for ${p.name}`}>
        Plan
      </Button>
    </li>
  );
}
