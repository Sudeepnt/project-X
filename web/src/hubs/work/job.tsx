/** One job: its steps and quality checks, the time logged, what it cost and earned, and its orders. */
import { CheckCircle2, Circle } from "lucide-react";
import { useState } from "react";
import { DataTable, Facts, FormSheet, Loaded, Section } from "@/components/kit";
import { OwnOn } from "@/components/own/on";
import { Badge, Button, EmptyState, Field, Input, PageHeader, Segmented } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatMoney, formatNumber, formatPercent } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { listQuery, refresh } from "./data";
import { LogTimeSheet, OrderSheet } from "./forms";
import { stepsDone } from "./jobs";
import { contactPath, dealsPath, workRecord } from "./links";
import type { Check, Job, Margin, Order, Step, TimeEntry } from "./types";
import { Back, Bar, billingWord, day, duration, Go, JobBadge, Note, OrderBadge, today, useGo } from "./words";

export function JobPage({ bid, id }: { bid: string; id: string }) {
  const job = useApi<Job>(bpath(bid, `/ops/projects/${id}`));
  return (
    <div>
      <Back bid={bid} tab="jobs">
        Jobs
      </Back>
      <Loaded query={job}>{(j) => <JobView bid={bid} job={j} />}</Loaded>
    </div>
  );
}

function JobView({ bid, job }: { bid: string; job: Job }) {
  const [sheet, setSheet] = useState<"time" | "order" | null>(null);
  const [checking, setChecking] = useState<Step | null>(null);
  const again = refresh(bid, "/ops/projects", "/success/onboarding");
  const hold = useAction((reason: string) => api.post(bpath(bid, `/ops/projects/${job.id}/hold`), { reason }), {
    invalidate: again,
    success: "Job put on hold",
  });
  const resume = useAction(() => api.post(bpath(bid, `/ops/projects/${job.id}/resume`)), {
    invalidate: again,
    success: "Job is under way again",
  });
  const done = stepsDone(job);
  const finished = job.status === "done";
  return (
    <>
      <PageHeader
        title={job.name}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <JobBadge value={job.status} />
            {job.customer_name && job.contact_id ? (
              <Go to={contactPath(bid, job.contact_id)}>{job.customer_name}</Go>
            ) : null}
            {job.due_on ? <span>Due {day(job.due_on)}</span> : null}
          </span>
        }
        actions={
          <>
            {!finished ? <Button onClick={() => setSheet("time")}>Log time</Button> : null}
            <Button onClick={() => setSheet("order")}>Order from a supplier</Button>
            {job.status === "on_hold" ? (
              <Button variant="primary" loading={resume.isPending} onClick={() => resume.mutate()}>
                Take off hold
              </Button>
            ) : !finished ? (
              <Button
                variant="ghost"
                loading={hold.isPending}
                onClick={async () => {
                  const reason = await ask({
                    title: "Put this job on hold?",
                    body: "It stays in your list, marked on hold, until you take it off again.",
                    confirmLabel: "Put on hold",
                    input: { label: "Why", placeholder: "Waiting for the customer's brief", required: true },
                  });
                  if (reason) hold.mutate(reason);
                }}
              >
                Put on hold
              </Button>
            ) : null}
          </>
        }
      />
      {job.status === "on_hold" ? (
        <Note className="mb-5 bg-warning/12 text-foreground">
          <span className="font-medium">On hold.</span> {job.hold_reason ?? "No reason was given."}
        </Note>
      ) : null}

      <Section
        title="Steps"
        subtitle={
          finished
            ? "Every step is done. A quality check that fails sends its step, and the job, back."
            : job.quality_gate
              ? "Tick each step when it is done. A key step needs a passed quality check first."
              : "Tick each step when it is done. The job finishes with its last step."
        }
        flush
        action={
          <span className="w-32 shrink-0 text-end">
            <span className="mb-1 block text-[13px] text-foreground/80">
              {done} of {job.tasks.length} done
            </span>
            <Bar value={done} of={job.tasks.length} />
          </span>
        }
      >
        {job.tasks.length ? (
          <ul className="divide-y divide-border border-t border-border">
            {job.tasks.map((t) => (
              <StepRow key={t.id} bid={bid} job={job} step={t} onCheck={() => setChecking(t)} />
            ))}
          </ul>
        ) : (
          <EmptyState title="This job has no steps" />
        )}
      </Section>

      <div className="grid gap-5 lg:grid-cols-2">
        <Profit bid={bid} job={job} />
        <Section title="About this job">
          <Facts
            rows={[
              [
                "Customer",
                job.customer_name && job.contact_id ? (
                  <Go key="c" to={contactPath(bid, job.contact_id)}>
                    {job.customer_name}
                  </Go>
                ) : (
                  job.customer_name
                ),
              ],
              ["Started", day(job.started_on)],
              ["Due", job.due_on ? day(job.due_on) : null],
              ["Finished", job.done_at ? formatDate(job.done_at, { day: "numeric", month: "short" }) : null],
              ["How it is invoiced", billingWord(job.billing)],
              [
                "Came from",
                job.deal_id ? (
                  <Go key="d" to={dealsPath(bid)}>
                    A won deal
                  </Go>
                ) : null,
              ],
              ["Kickoff call", job.kickoff_event_id ? "Booked when the job started" : null],
            ]}
          />
        </Section>
      </div>

      <div className="mb-4 grid items-start gap-5 empty:hidden lg:grid-cols-2">
        <OwnOn bid={bid} kind="project" id={job.id} name={job.name} />
      </div>
      <TimeLogged bid={bid} job={job} onLog={finished ? undefined : () => setSheet("time")} />
      <JobOrders bid={bid} job={job} onOrder={() => setSheet("order")} />

      {sheet === "time" ? <LogTimeSheet bid={bid} job={job} onClose={() => setSheet(null)} /> : null}
      {sheet === "order" ? <OrderSheet bid={bid} job={job} onClose={() => setSheet(null)} /> : null}
      {checking ? <CheckSheet bid={bid} job={job} step={checking} onClose={() => setChecking(null)} /> : null}
    </>
  );
}

/* ------------------------------------------------------------------ steps */

function checkLine(check: Check): string {
  const when = check.checked_at ? formatDate(check.checked_at) : "";
  if (check.passed) return when ? `Quality check passed on ${when}` : "Quality check passed";
  return when ? `Quality check not passed on ${when}: sent back to be redone` : "Quality check not passed: sent back";
}

function StepRow({ bid, job, step, onCheck }: { bid: string; job: Job; step: Step; onCheck: () => void }) {
  const isDone = step.status === "done";
  const late = !isDone && !!step.due_on && step.due_on < today();
  const needsCheck = !!job.quality_gate && step.milestone && !isDone && !step.last_check?.passed;
  const tick = useAction(() => api.post<Job>(bpath(bid, `/ops/tasks/${step.id}/done`)), {
    invalidate: refresh(bid, "/ops/projects", "/success/onboarding"),
    success: (r) => (r.status === "done" ? "Job finished. Its profit is worked out below." : "Step marked done"),
  });
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
      {isDone ? (
        <CheckCircle2 className="size-5 shrink-0 text-success" aria-hidden />
      ) : (
        <Circle className="size-5 shrink-0 text-muted-foreground" aria-hidden />
      )}
      <div className="min-w-0 flex-1 basis-56">
        <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
          {step.title}
          {step.milestone ? <Badge tone="accent">Key step</Badge> : null}
          {isDone ? <Badge tone="good">Done</Badge> : late ? <Badge tone="critical">Late</Badge> : null}
        </p>
        <p className="text-[13px] text-muted-foreground">
          {step.due_on ? (late ? `Was due ${day(step.due_on)}` : `Due ${day(step.due_on)}`) : "No date"}
        </p>
        {step.billable_minor > 0 && job.currency ? (
          <p className="text-[13px] text-muted-foreground">
            {isDone
              ? `${formatMoney(step.billable_minor, job.currency)} was invoiced for this step.`
              : `Marking this done drafts an invoice for ${formatMoney(step.billable_minor, job.currency)}. Sending it waits for your yes.`}
          </p>
        ) : null}
        {step.last_check ? (
          <p className={step.last_check.passed ? "text-[13px] text-success" : "text-[13px] text-destructive"}>
            {checkLine(step.last_check)}
          </p>
        ) : needsCheck ? (
          <p className="text-[13px] text-muted-foreground">
            Needs a passed quality check before it can be marked done.
          </p>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {step.milestone ? (
          <Button size="sm" variant={needsCheck ? "primary" : "secondary"} onClick={onCheck}>
            Check quality
          </Button>
        ) : null}
        {!isDone && !needsCheck ? (
          <Button size="sm" variant="primary" loading={tick.isPending} onClick={() => tick.mutate()}>
            Mark done
          </Button>
        ) : null}
      </div>
    </li>
  );
}

function CheckSheet({ bid, job, step, onClose }: { bid: string; job: Job; step: Step; onClose: () => void }) {
  const lines = job.quality_checklist ?? [];
  const [answers, setAnswers] = useState<Record<string, "yes" | "no" | undefined>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const save = useAction(
    () =>
      api.post<Check>(bpath(bid, `/ops/tasks/${step.id}/quality`), {
        results: Object.fromEntries(lines.map((l) => [l, answers[l] === "yes"])),
        notes: Object.fromEntries(lines.filter((l) => notes[l]?.trim()).map((l) => [l, (notes[l] ?? "").trim()])),
      }),
    {
      invalidate: refresh(bid, "/ops/projects"),
      success: (r) =>
        r.passed ? "Check passed. The step can be marked done." : "Not passed. The step goes back to be redone.",
      onSuccess: onClose,
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Check quality"
      subtitle={step.title}
      submit="Save check"
      pending={save.isPending}
      disabled={!lines.length || lines.some((l) => !answers[l])}
      onSubmit={() => save.mutate()}
    >
      <Note>
        Answer every line. One No means the check is not passed: a step already marked done goes back to be redone.
      </Note>
      {lines.map((line) => (
        <fieldset key={line} className="space-y-2 rounded-xl p-3.5 ring-1 ring-border">
          <legend className="sr-only">{line}</legend>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="min-w-0 flex-1 basis-48 text-sm font-medium">{line}</p>
            <Segmented
              size="sm"
              value={answers[line] ?? ("" as "yes")}
              onChange={(v) => setAnswers({ ...answers, [line]: v })}
              options={[
                { value: "yes", label: "Yes" },
                { value: "no", label: "No" },
              ]}
            />
          </div>
          <Field label="Note" hint={answers[line] === "no" ? "Say what has to be redone." : "Optional."}>
            {(id) => (
              <Input
                id={id}
                maxLength={300}
                value={notes[line] ?? ""}
                onChange={(e) => setNotes({ ...notes, [line]: e.target.value })}
              />
            )}
          </Field>
        </fieldset>
      ))}
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ profit, time, orders */

function Profit({ bid, job }: { bid: string; job: Job }) {
  const margin = useApi<Margin>(bpath(bid, `/ops/projects/${job.id}/margin`));
  return (
    <Section
      title={job.status === "done" ? "Profit" : "Profit so far"}
      subtitle="What the job earned, less the time and the orders it took."
    >
      <Loaded query={margin} rows={2}>
        {(m) => (
          <Facts
            rows={[
              ["Invoiced", formatMoney(m.revenue_minor, m.currency)],
              ["Cost of the time logged", formatMoney(m.time_cost_minor, m.currency)],
              ["Orders and bills for this job", formatMoney(m.other_cost_minor, m.currency)],
              [
                "Profit",
                <span key="p" className={m.margin_minor < 0 ? "font-semibold text-destructive" : "font-semibold"}>
                  {formatMoney(m.margin_minor, m.currency)}
                </span>,
              ],
              [
                "Profit as a share of what was invoiced",
                m.margin_bp == null ? null : formatPercent(m.margin_bp / 10000),
              ],
              [
                "Delivered on time",
                m.on_time == null ? "Not finished yet" : m.on_time ? "Yes" : "No, after its due date",
              ],
              ["Times a step was sent back", formatNumber(m.rework)],
            ]}
          />
        )}
      </Loaded>
    </Section>
  );
}

function TimeLogged({ bid, job, onLog }: { bid: string; job: Job; onLog?: () => void }) {
  const entries = useList<TimeEntry>(bpath(bid, `/ops/time?project_id=${job.id}`));
  return (
    <Section
      title="Time logged"
      flush
      action={
        onLog ? (
          <Button size="sm" onClick={onLog}>
            Log time
          </Button>
        ) : undefined
      }
    >
      <Loaded query={listQuery(entries)} rows={2}>
        {(rows) => (
          <DataTable
            label="Time logged on this job"
            rows={rows}
            rowKey={(t) => t.id}
            hasMore={entries.hasMore}
            onMore={entries.more}
            loadingMore={entries.loadingMore}
            empty={
              <EmptyState
                title="No time logged yet"
                body="Log the hours worked on this job to see what it really cost."
                action={
                  onLog ? (
                    <Button variant="primary" onClick={onLog}>
                      Log time
                    </Button>
                  ) : undefined
                }
              />
            }
            columns={timeColumns(false)}
          />
        )}
      </Loaded>
    </Section>
  );
}

export function timeColumns(withJob: boolean) {
  return [
    {
      header: "Who",
      cell: (t: TimeEntry) => t.person_name ?? <span className="text-muted-foreground">Someone no longer listed</span>,
    },
    ...(withJob ? [{ header: "Job", cell: (t: TimeEntry) => t.project_name ?? "—" }] : []),
    { header: "Day", className: "whitespace-nowrap", cell: (t: TimeEntry) => day(t.day) },
    { header: "Time", className: "whitespace-nowrap", cell: (t: TimeEntry) => duration(t.minutes) },
    {
      header: "Billable",
      wide: true,
      cell: (t: TimeEntry) => (t.billable ? "Yes" : "No"),
    },
    { header: "Note", wide: true, cell: (t: TimeEntry) => t.note || <span className="text-muted-foreground">—</span> },
  ];
}

function JobOrders({ bid, job, onOrder }: { bid: string; job: Job; onOrder: () => void }) {
  const orders = useList<Order>(bpath(bid, "/ops/purchase-orders"));
  const go = useGo();
  return (
    <Section
      title="Orders for this job"
      subtitle="Their cost counts once an order is sent."
      flush
      action={
        <Button size="sm" onClick={onOrder}>
          Order from a supplier
        </Button>
      }
    >
      <Loaded query={listQuery(orders)} rows={2}>
        {(all) => (
          <DataTable
            label="Orders for this job"
            rows={all.filter((o) => o.project_id === job.id)}
            rowKey={(o) => o.id}
            onRowClick={(o) => go(workRecord(bid, o.id))}
            empty={<EmptyState title="Nothing ordered for this job" />}
            columns={[
              {
                header: "Order",
                cell: (o) => (
                  <span className="block">
                    <span className="block font-medium">{o.vendor_name ?? o.number}</span>
                    <span className="block text-[13px] text-muted-foreground">{o.description}</span>
                  </span>
                ),
              },
              {
                header: "Amount",
                align: "right",
                className: "whitespace-nowrap",
                cell: (o) => formatMoney(o.amount_minor, o.currency),
              },
              { header: "Needed by", className: "whitespace-nowrap", cell: (o) => day(o.due_on) },
              {
                header: "Status",
                cell: (o) => <OrderBadge value={o.status} />,
              },
            ]}
          />
        )}
      </Loaded>
    </Section>
  );
}
