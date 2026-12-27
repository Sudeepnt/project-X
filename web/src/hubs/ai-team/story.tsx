/** One piece of work told from the start: what the AI worked out, what changed because of it, what it asked. */
import { Bot, CircleHelp, Dot } from "lucide-react";
import { useState } from "react";
import { Loaded, Section } from "@/components/kit";
import { Button, PageHeader, Sheet } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { aiCost, BackLink, decisionPath, Go, hubPath, Notice, Pill, thingPath, useWho, useWords } from "./parts";
import type { Again, Step, Story } from "./types";
import { outcomeWord, pieceTitle, pieceWord, taskWord } from "./words";

export function StoryPage({ bid, id }: { bid: string; id: string }) {
  const q = useApi<Story>(bpath(bid, `/traces/${id}`));
  const { edits } = useWho(bid);
  const [again, setAgain] = useState<Again | null>(null);
  const run = useAction((call: string) => api.post<Again>(bpath(bid, `/traces/calls/${call}/replay`), {}), {
    onSuccess: setAgain,
  });
  return (
    <div>
      <BackLink to={hubPath(bid)} search={{ tab: "happened" }} label="What happened" />
      <Loaded query={q} rows={5}>
        {(s) => {
          const cost = aiCost(s.cost_usd);
          const began = s.steps[0]?.at;
          return (
            <>
              <PageHeader
                title={pieceTitle({ task: s.task, work: s.steps.filter((x) => x.kind === "model").map((x) => x.name) })}
                subtitle={[began ? formatDateTime(began) : null, cost ?? "It cost nothing"].filter(Boolean).join(". ")}
                actions={s.status ? <Pill word={pieceWord(s.status)} /> : null}
              />
              {s.error ? (
                <Notice tone="critical">
                  It did not finish.
                  {s.attempts && s.attempts > 1 ? ` It was tried ${s.attempts} times.` : ""}
                  <span className="mt-1 block text-[13px] break-words text-foreground/80">{s.error}</span>
                </Notice>
              ) : null}
              <Section title="Step by step">
                {s.steps.length ? (
                  <ol className="space-y-5">
                    {s.steps.map((step) => (
                      <StepRow
                        key={`${step.kind}${step.id}`}
                        bid={bid}
                        s={step}
                        onAgain={edits && step.replayable ? () => run.mutate(step.id) : undefined}
                        busy={run.isPending && run.variables === step.id}
                      />
                    ))}
                  </ol>
                ) : (
                  <p className="text-sm text-foreground/80">No steps were kept for this one.</p>
                )}
              </Section>
            </>
          );
        }}
      </Loaded>
      <Sheet
        open={!!again}
        onOpenChange={(o) => !o && setAgain(null)}
        title="Asked again"
        subtitle="The AI got exactly the same question. Nothing was sent or changed."
      >
        {again ? (
          <div className="space-y-4">
            <Notice tone={again.same ? "good" : "neutral"} className="mb-0">
              {again.same ? "It gave the same answer." : "It gave a different answer this time."}
            </Notice>
            <Answer title="First time" text={again.original} />
            {again.same ? null : <Answer title="This time" text={again.replay} />}
          </div>
        ) : null}
      </Sheet>
    </div>
  );
}

function StepRow({ bid, s, onAgain, busy }: { bid: string; s: Step; onAgain?: () => void; busy: boolean }) {
  const words = useWords(bid);
  const Icon = s.kind === "model" ? Bot : s.kind === "decision" ? CircleHelp : Dot;
  const about = s.subject && s.subject.kind !== "decision" && words.onMap(s.subject.kind) ? s.subject : null;
  return (
    <li className="flex gap-3">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-muted text-foreground/80">
        <Icon className={s.kind === "event" ? "size-6" : "size-4"} aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <p className="text-sm font-medium break-words">
            {s.kind === "model"
              ? taskWord(s.name)
              : s.kind === "decision"
                ? (s.title ?? words.action(s.name))
                : words.event(s.name)}
          </p>
          {s.kind === "decision" && s.status ? <Pill word={outcomeWord(s.status)} /> : null}
        </div>
        <p className="text-[13px] text-muted-foreground">
          {formatDateTime(s.at)}
          {s.kind === "model" && s.cached ? ". It used an answer it had worked out before" : ""}
          {s.kind === "model" && aiCost(s.cost_usd) ? `. ${aiCost(s.cost_usd)}` : ""}
          {s.kind === "decision" ? ". Asked by the AI" : ""}
        </p>
        {s.error ? <p className="mt-0.5 text-[13px] text-destructive break-words">{s.error}</p> : null}
        <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px]">
          {s.kind === "decision" ? <Go to={decisionPath(bid, s.id)}>Open the decision</Go> : null}
          {about ? (
            <Go to={thingPath(bid, about.id)} search={{ kind: about.kind }}>
              Open what it was about
            </Go>
          ) : null}
          {onAgain ? (
            <Button variant="plain" className="px-0 text-[13px]" loading={busy} onClick={onAgain}>
              Ask it the same again
            </Button>
          ) : null}
        </div>
      </div>
    </li>
  );
}

/** One answer in words: "kind: preference, value: calls after lunch". Lists go one under the other. */
function say(value: unknown): string {
  if (value === null || value === undefined || value === "") return "nothing";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (Array.isArray(value)) return value.length ? value.map(say).join("\n") : "nothing";
  if (typeof value === "object")
    return Object.entries(value)
      .filter(([k, v]) => k !== "key" && v !== "" && v !== null)
      .map(([k, v]) => `${k.replace(/_/g, " ")}: ${say(v)}`)
      .join(", ");
  return String(value);
}

/** What the AI answered. Often a small set of named facts: shown as such, not as code. */
function Answer({ title, text }: { title: string; text: string | null }) {
  let facts: [string, unknown][] | null = null;
  try {
    const read = JSON.parse(text ?? "");
    if (read && typeof read === "object" && !Array.isArray(read)) facts = Object.entries(read);
  } catch {
    facts = null;
  }
  return (
    <div>
      <p className="mb-1.5 text-[13px] font-medium text-foreground/80">{title}</p>
      <div className="rounded-xl bg-muted px-3.5 py-2.5 text-sm break-words whitespace-pre-wrap">
        {text === null
          ? "The first answer was not kept."
          : facts
            ? facts.map(([k, v]) => (
                <p key={k}>
                  <span className="text-muted-foreground">{k.replace(/_/g, " ")}: </span>
                  {say(v)}
                </p>
              ))
            : text}
      </div>
    </div>
  );
}
