/** How the work of one skill is done, step by step, and writing it your own way. */
import { ArrowDown, ArrowUp, Plus, X } from "lucide-react";
import { useState } from "react";
import { FormSheet, Loaded, Section } from "@/components/kit";
import { Button, Field, Input, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { useWho } from "./parts";
import type { HowDone } from "./types";
import { stepsBy } from "./words";

const MOST = 30;

export function StepsSection({ bid, skill }: { bid: string; skill: string }) {
  const path = bpath(bid, `/sops/${encodeURIComponent(skill)}`);
  const q = useApi<HowDone>(path);
  const { owner } = useWho(bid);
  const [from, setFrom] = useState<string[] | null>(null);
  const save = useAction((body: { steps: string[]; change: string }) => api.put(path, body), {
    invalidate: [bpath(bid, "/sops"), bpath(bid, "/packs"), bpath(bid, "/playbooks"), bpath(bid, "/autonomy")],
    success: "Saved. From now on the work is done this way.",
    onSuccess: () => setFrom(null),
  });
  const standard = async () => {
    const yes = await ask({
      title: "Go back to the standard way?",
      body: "Your own steps stop being used. They stay in the list below, so you can bring them back.",
      confirmLabel: "Go back to standard",
    });
    if (yes) save.mutate({ steps: [], change: "Back to the standard way" });
  };
  return (
    <Section
      title="How the work is done"
      subtitle={q.data ? stepsBy(q.data.in_force.by) : undefined}
      action={
        owner && q.data ? (
          <div className="flex flex-wrap gap-2">
            {q.data.in_force.by === "business" ? (
              <Button size="sm" variant="ghost" loading={save.isPending} onClick={standard}>
                Use the standard way
              </Button>
            ) : null}
            <Button size="sm" onClick={() => setFrom(q.data?.in_force.steps ?? [])}>
              Write it my way
            </Button>
          </div>
        ) : null
      }
    >
      <Loaded query={q} rows={3}>
        {(d) => (
          <>
            <ol className="list-decimal space-y-1.5 ps-5 text-sm">
              {d.in_force.steps.map((s) => (
                <li key={s} className="break-words">
                  {s}
                </li>
              ))}
            </ol>
            {d.your_versions.length ? (
              <details className="mt-4 text-sm">
                <summary className="cursor-pointer font-medium text-link">Earlier ways you wrote</summary>
                <ul className="mt-2 divide-y divide-border">
                  {d.your_versions.map((v) => (
                    <li key={v.version} className="flex flex-wrap items-center justify-between gap-3 py-2">
                      <div className="min-w-0">
                        <p className="break-words">{v.change || "No note"}</p>
                        <p className="text-[13px] text-muted-foreground">{formatDate(v.at)}</p>
                      </div>
                      {owner && v.steps.length ? (
                        <Button size="sm" variant="ghost" onClick={() => setFrom(v.steps)}>
                          Start from this one
                        </Button>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </details>
            ) : null}
          </>
        )}
      </Loaded>
      {from ? (
        <Editor from={from} pending={save.isPending} onClose={() => setFrom(null)} onSave={(b) => save.mutate(b)} />
      ) : null}
    </Section>
  );
}

let next = 0;
const row = (text: string) => ({ key: ++next, text });

function Editor({
  from,
  pending,
  onClose,
  onSave,
}: {
  from: string[];
  pending: boolean;
  onClose: () => void;
  onSave: (body: { steps: string[]; change: string }) => void;
}) {
  const [steps, setSteps] = useState(() => (from.length ? from : [""]).map(row));
  const [change, setChange] = useState("");
  const written = steps.map((s) => s.text.trim()).filter(Boolean);
  const move = (i: number, by: number) => {
    const to = [...steps];
    const [one] = to.splice(i, 1);
    if (one) to.splice(i + by, 0, one);
    setSteps(to);
  };
  return (
    <FormSheet
      open
      onClose={onClose}
      title="How should this be done?"
      subtitle="Write it the way you would explain it to a new person. The AI follows these steps, and asks you first again until it has earned your trust with them."
      submit="Use these steps"
      pending={pending}
      disabled={!written.length}
      onSubmit={() => onSave({ steps: written, change: change.trim() })}
    >
      <ol className="space-y-2">
        {steps.map((s, i) => (
          <li key={s.key} className="flex items-start gap-2">
            <span className="w-5 pt-2.5 text-end text-[13px] text-muted-foreground tabular">{i + 1}</span>
            <Textarea
              aria-label={`Step ${i + 1}`}
              rows={2}
              maxLength={500}
              className="min-h-0 flex-1"
              value={s.text}
              onChange={(e) => setSteps(steps.map((x) => (x.key === s.key ? { ...x, text: e.target.value } : x)))}
            />
            <div className="flex flex-col">
              <Button
                variant="ghost"
                size="sm"
                className="px-1.5"
                aria-label={`Move step ${i + 1} up`}
                disabled={i === 0}
                onClick={() => move(i, -1)}
                icon={<ArrowUp className="size-4" />}
              />
              <Button
                variant="ghost"
                size="sm"
                className="px-1.5"
                aria-label={`Move step ${i + 1} down`}
                disabled={i === steps.length - 1}
                onClick={() => move(i, 1)}
                icon={<ArrowDown className="size-4" />}
              />
            </div>
            <Button
              variant="ghost"
              size="sm"
              className="px-1.5"
              aria-label={`Remove step ${i + 1}`}
              onClick={() => setSteps(steps.filter((x) => x.key !== s.key))}
              icon={<X className="size-4" />}
            />
          </li>
        ))}
      </ol>
      <Button
        size="sm"
        disabled={steps.length >= MOST}
        icon={<Plus className="size-4" />}
        onClick={() => setSteps([...steps, row("")])}
      >
        Add a step
      </Button>
      <Field label="What did you change, and why?" hint="A note for later, if you like.">
        {(id) => <Input id={id} maxLength={200} value={change} onChange={(e) => setChange(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}
