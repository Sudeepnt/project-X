/** Jobs on websites: fixed lists of steps the AI does in a browser, where there is no other way to connect. */

import { Globe, Plus } from "lucide-react";
import { useState } from "react";
import { Loaded, LoadedList, Section, useParam } from "@/components/kit";
import { CardHere, WaitsHere } from "@/components/review";
import { Badge, Button, EmptyState, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatDateTime, sentence, timeAgo } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { extrasPaths, GoPath, Notice, OwnerOnly, Pill, Reach, useIsOwner } from "./parts";
import { DOES, stepSentence } from "./steps";
import type { Job, Run } from "./types";
import { JobForm } from "./web-task-form";
import { runMoving, runWord } from "./words";

export function WebTasksTab({ bid }: { bid: string }) {
  const jobs = useApi<{ items: Job[] }>(bpath(bid, "/browser/scripts"));
  const [soon, setSoon] = useState(false);
  const runs = useList<Run>(bpath(bid, "/browser/runs?limit=20"), "items", {
    refetchInterval: soon ? 3000 : undefined,
  });
  const moving = (runs.rows ?? []).some(runMoving);
  if (moving !== soon) setSoon(moving);
  const owner = useIsOwner(bid);
  const [open, setOpen] = useParam("job");
  const [run, setRun] = useParam("open");
  const [form, setForm] = useState<{ from?: Job } | null>(null);
  const add = owner ? (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setForm({})}>
      New job
    </Button>
  ) : undefined;
  return (
    <>
      <Section
        title="What the AI may do on websites for you"
        subtitle="For a website that can't be connected any other way: reading a bill, filling in a form. You write the steps once; it follows only those, on only the sites you list."
        action={add}
        flush
      >
        <Loaded query={jobs} rows={3}>
          {(d) =>
            d.items.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {d.items.map((j) => (
                  <li key={j.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-4">
                    <div className="min-w-0 flex-1 basis-64">
                      <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                        {j.name}
                        <Badge tone={j.read_only ? "neutral" : "warning"} className="tracking-normal">
                          {j.read_only ? "Only reads" : "Changes something there"}
                        </Badge>
                      </p>
                      <p className="mt-0.5 text-sm text-foreground/80">
                        {j.steps.length === 1 ? "1 step" : `${j.steps.length} steps`} on {j.allowed_hosts.join(", ")}
                      </p>
                    </div>
                    <Button onClick={() => setOpen(j.id)} aria-label={`Look and start: ${j.name}`}>
                      Look and start
                    </Button>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<Globe className="size-5" aria-hidden />}
                title="No jobs yet"
                body="Think of a website you open every month to copy a number or press the same buttons. That can be a job."
                action={add}
              />
            )
          }
        </Loaded>
        <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
          Would you rather have someone set this up?{" "}
          <GoPath path={areaPath(bid, "experts")}>Ask a professional for a price</GoPath>.
        </p>
      </Section>
      <Section
        title="What was done"
        subtitle="Every time a job was started, with what was read and pictures of the page."
        flush
      >
        <LoadedList list={runs} rows={3}>
          {(rows) =>
            rows.length ? (
              <>
                <ul className="divide-y divide-border border-t border-border">
                  {rows.map((r) => (
                    <li key={r.id}>
                      <button
                        type="button"
                        className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3 text-start hover:bg-muted"
                        onClick={() => setRun(r.id)}
                      >
                        <span className="min-w-0 flex-1 basis-52 text-sm">
                          {r.script_name ?? "A job that was removed"}
                        </span>
                        <Pill word={runWord(r)} />
                        <span className="text-[13px] text-muted-foreground">{timeAgo(r.created_at)}</span>
                      </button>
                      {r.status === "waiting" && r.decision_status === "pending" ? (
                        <CardHere bid={bid} id={r.decision_id} className="px-5 pb-3" />
                      ) : null}
                    </li>
                  ))}
                </ul>
                {runs.hasMore ? (
                  <div className="border-t border-border px-5 py-3 text-center">
                    <Button variant="ghost" size="sm" loading={runs.loadingMore} onClick={() => runs.more()}>
                      Show more
                    </Button>
                  </div>
                ) : null}
              </>
            ) : (
              <EmptyState title="Nothing was started yet" body="When you start a job, you can follow it here." />
            )
          }
        </LoadedList>
      </Section>
      {open ? (
        <JobSheet
          bid={bid}
          job={jobs.data?.items.find((j) => j.id === open)}
          ready={!!jobs.data}
          owner={owner}
          onClose={() => setOpen(null)}
          onStarted={(id) => {
            setOpen(null);
            setRun(id);
          }}
          onChange={(j) => {
            setOpen(null);
            setForm({ from: j });
          }}
        />
      ) : null}
      {run ? (
        <RunSheet bid={bid} id={run} jobs={jobs.data?.items ?? []} owner={owner} onClose={() => setRun(null)} />
      ) : null}
      {form ? <JobForm bid={bid} from={form.from} onClose={() => setForm(null)} onMade={(id) => setOpen(id)} /> : null}
    </>
  );
}

/** What a job may see and do, from its own steps: nothing it isn't told to. */
export function JobReach({ job }: { job: Pick<Job, "allowed_hosts" | "steps" | "read_only" | "uses_secret"> }) {
  return (
    <Reach
      sees={[
        `Pages on ${job.allowed_hosts.join(", ")}, and nowhere else`,
        ...(job.uses_secret ? ["The sign-in details you stored for it. The AI itself never sees them"] : []),
      ]}
      does={["Exactly the steps below, in this order, and it stops at the first one that doesn't work"]}
      never={
        job.read_only
          ? "It is marked as only reading, so it may later run without asking, if your approval rules allow that."
          : "It changes something on that website, so it waits for your yes every single time."
      }
    />
  );
}

export function StepList({ steps }: { steps: Job["steps"] }) {
  return (
    <ol className="list-decimal space-y-1.5 ps-6 text-sm">
      {steps.map((s, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: the steps have a fixed order
        <li key={i} className="break-words">
          {stepSentence(s)}
        </li>
      ))}
    </ol>
  );
}

function JobSheet({
  bid,
  job,
  ready,
  owner,
  onClose,
  onStarted,
  onChange,
}: {
  bid: string;
  job: Job | undefined;
  ready: boolean;
  owner: boolean;
  onClose: () => void;
  onStarted: (id: string) => void;
  onChange: (j: Job) => void;
}) {
  const again = { invalidate: extrasPaths(bid, "/browser") };
  const start = useAction(() => api.post<Run & { decision: string }>(bpath(bid, `/browser/scripts/${job?.id}/run`)), {
    ...again,
    success: (r) =>
      r.decision === "blocked"
        ? "Your approval rules don't allow this"
        : r.decision === "shadow"
          ? "Written down, but not done: this is still only being practised"
          : r.decision === "manual_task"
            ? "Your approval rules leave this one to you"
            : r.decision === "running"
              ? "Started"
              : "It waits for your yes",
    onSuccess: (r) => onStarted(r.id),
  });
  const drop = useAction(() => api.delete(bpath(bid, `/browser/scripts/${job?.id}`)), {
    ...again,
    success: "Removed",
    onSuccess: onClose,
  });
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title={job?.name ?? "This job"} subtitle={job?.description}>
      {job ? (
        <div className="space-y-6">
          <JobReach job={job} />
          <div>
            <h3 className="mb-2 text-[13px] font-semibold text-foreground/80">The steps</h3>
            <StepList steps={job.steps} />
          </div>
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" loading={start.isPending} onClick={() => start.mutate()}>
              Start it now
            </Button>
            {owner ? (
              <>
                <Button onClick={() => onChange(job)}>Change</Button>
                <Button
                  variant="ghost"
                  loading={drop.isPending}
                  onClick={async () => {
                    const sure = await ask({
                      title: `Remove “${job.name}”?`,
                      body: "It can't be started any more, and its stored sign-in details are deleted. What it did stays in the list.",
                      confirmLabel: "Remove it",
                      destructive: true,
                    });
                    if (sure) drop.mutate();
                  }}
                >
                  Remove
                </Button>
              </>
            ) : null}
          </div>
          {owner ? null : <OwnerOnly />}
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">{ready ? "This job was removed." : "Loading"}</p>
      )}
    </Sheet>
  );
}

const didWord = (d: string) => DOES.find(([k]) => k === d)?.[1] ?? sentence(d);

/** After a job fails, or when the owner set it so, the rules leave the next one to a person: say so, and the way back. */
function LeftToYou({ bid, r, readOnly, owner }: { bid: string; r: Run; readOnly?: boolean; owner: boolean }) {
  const action = readOnly ? "spine.browser.read" : "spine.browser.submit";
  const letAsk = useAction(() => api.put(bpath(bid, `/autonomy/${action}`), { level: "ask_first" }), {
    invalidate: [bpath(bid, "/autonomy")],
    success: "From now on it asks you first. Start the job again.",
  });
  return (
    <Notice tone="warning">
      Your approval rules leave jobs like this to you, so it doesn't start by itself. That can also happen after
      something went wrong with one.
      <div className="mt-3 flex flex-wrap items-center gap-3">
        {owner && readOnly !== undefined ? (
          <Button size="sm" loading={letAsk.isPending} onClick={() => letAsk.mutate()}>
            Let it ask me instead
          </Button>
        ) : null}
        {r.decision_id && r.decision_status === "pending" ? (
          <CardHere bid={bid} id={r.decision_id} className="flex-1 basis-72" />
        ) : null}
      </div>
    </Notice>
  );
}

function RunSheet({
  bid,
  id,
  jobs,
  owner,
  onClose,
}: {
  bid: string;
  id: string;
  jobs: Job[];
  owner: boolean;
  onClose: () => void;
}) {
  const [soon, setSoon] = useState(false);
  const run = useApi<Run>(bpath(bid, `/browser/runs/${id}`), { refetchInterval: soon ? 2500 : undefined });
  const moving = !!run.data && runMoving(run.data);
  if (moving !== soon) setSoon(moving);
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={run.data ? (run.data.script_name ?? "A job that was removed") : "One moment"}
      subtitle={run.data?.created_at ? `Asked for on ${formatDateTime(run.data.created_at)}` : undefined}
    >
      <Loaded query={run} rows={3}>
        {(r) => {
          const job = jobs.find((j) => j.id === r.script_id);
          const mine = r.decision_kind === "manual_task";
          const waiting = r.status === "waiting" && r.decision_status === "pending" && !mine;
          const outputs = Object.entries(r.outputs);
          const pictures = Object.entries(r.screenshots);
          return (
            <div className="space-y-6">
              <Pill word={runWord(r)} />
              {waiting && r.decision_id ? (
                <WaitsHere bid={bid} id={r.decision_id}>
                  Nothing has been done yet.
                </WaitsHere>
              ) : null}
              {mine && r.status === "waiting" ? (
                <LeftToYou bid={bid} r={r} readOnly={job?.read_only} owner={owner} />
              ) : null}
              {r.error ? (
                <Notice tone="critical">
                  <span className="font-medium">It stopped here.</span> {plainError(r.error)}
                </Notice>
              ) : null}
              {outputs.length ? (
                <div>
                  <h3 className="mb-2 text-[13px] font-semibold text-foreground/80">What it wrote down</h3>
                  <dl className="divide-y divide-border rounded-xl ring-1 ring-border">
                    {outputs.map(([k, v]) => (
                      <div key={k} className="px-4 py-3">
                        <dt className="text-[13px] text-muted-foreground">{k}</dt>
                        <dd className="text-sm break-words whitespace-pre-wrap">{v || "Nothing was there"}</dd>
                      </div>
                    ))}
                  </dl>
                </div>
              ) : null}
              {pictures.length ? (
                <div>
                  <h3 className="mb-2 text-[13px] font-semibold text-foreground/80">Pictures of the page</h3>
                  <div className="space-y-4">
                    {pictures.map(([k, src]) => (
                      <figure key={k}>
                        <a href={src} target="_blank" rel="noreferrer">
                          <img src={src} alt={`The page, ${k}`} className="w-full rounded-lg ring-1 ring-border" />
                        </a>
                        <figcaption className="mt-1 text-[13px] text-muted-foreground">{k}</figcaption>
                      </figure>
                    ))}
                  </div>
                </div>
              ) : null}
              {r.log.length ? (
                <div>
                  <h3 className="mb-2 text-[13px] font-semibold text-foreground/80">Step by step</h3>
                  <ol className="space-y-2 text-sm">
                    {r.log.map((l) => {
                      const s = job?.steps[l.step - 1];
                      return (
                        <li key={l.step} className="flex items-start justify-between gap-3">
                          <span className="min-w-0 break-words">
                            {l.step}. {s && s.do === l.do ? stepSentence(s) : didWord(l.do)}
                          </span>
                          <span className={l.ok ? "shrink-0 text-success" : "shrink-0 text-destructive"}>
                            {l.ok ? "Done" : "Didn't work"}
                          </span>
                        </li>
                      );
                    })}
                  </ol>
                </div>
              ) : job ? (
                <div>
                  <h3 className="mb-2 text-[13px] font-semibold text-foreground/80">The steps</h3>
                  <StepList steps={job.steps} />
                </div>
              ) : null}
            </div>
          );
        }}
      </Loaded>
    </Sheet>
  );
}

/** The server's reason, without its way of naming steps and without what only the person running the server can use. */
function plainError(error: string): string {
  if (/isn't installed|executable doesn't exist/i.test(error))
    return "There is no browser on this server yet, so jobs on websites can't run. The people who run it for you have to add one.";
  if (/net::ERR_ABORTED|net::ERR_BLOCKED/.test(error))
    return "The website sent it to a page that isn't on your list of sites. Add that site if you trust it.";
  if (/net::ERR_|NS_ERROR/.test(error)) return "The website couldn't be reached. Try again later.";
  const m = error.match(/^Step (\d+) \(\w+\): (.*)$/s);
  const what = (m?.[2] ?? error).split("\n")[0] ?? error;
  if (/Timeout \d+ms exceeded/.test(what))
    return `Step ${m?.[1] ?? ""}: it couldn't find that spot on the page. The website may have changed.`;
  return m ? `Step ${m[1]}: ${what.replace(/'/g, '"')}` : what;
}
