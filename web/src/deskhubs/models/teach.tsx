/** Which kinds of work have enough approved examples, and the sets of examples built from them. */
import { GraduationCap } from "lucide-react";
import { useState } from "react";
import { DataTable, Facts, FormSheet, Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import type { Models, Readiness, TrainingSet } from "./types";
import { hostWord, MODELS, taskWord } from "./words";

export function TeachTab() {
  const ready = useApi<{ items: Readiness[] }>(`${MODELS}/readiness`);
  const sets = useApi<{ items: TrainingSet[] }>(`${MODELS}/training-sets`);
  const [adding, setAdding] = useState<TrainingSet | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const build = useAction((task: string) => api.post<TrainingSet>(`${MODELS}/training-sets`, { task }), {
    invalidate: [`${MODELS}/training-sets`],
    success: (s) => `Built, with ${formatNumber(s.train_count + s.holdout_count)} examples`,
  });
  const start = async (r: Readiness) => {
    const sure = await ask({
      title: `Collect the examples for “${taskWord(r.task)}”?`,
      body: r.ready
        ? "Names, emails, phone numbers and links are taken out first. One in ten is kept aside to check the model with."
        : `There are ${formatNumber(r.approved_examples)} examples and a good model needs about ${formatNumber(r.needed)}. You can collect them now, but a model taught from so few will probably fail its check.`,
      confirmLabel: "Collect them",
    });
    if (!sure) return;
    setBusy(r.task);
    build.mutate(r.task);
  };
  return (
    <div>
      <Section
        title="Kinds of work"
        subtitle="Examples are work a person approved, from businesses that agreed to share theirs, in the last 180 days."
        flush
      >
        <Loaded query={ready}>
          {({ items }) => (
            <DataTable
              label="Kinds of work"
              rows={items}
              rowKey={(r) => r.task}
              empty={
                <EmptyState
                  icon={<GraduationCap className="size-6" />}
                  title="No examples yet"
                  body="They come from businesses that said yes to sharing their approved work, in their own settings. Until one does, there is nothing to teach from."
                />
              }
              columns={[
                { header: "Work", cell: (r) => <span className="font-medium">{taskWord(r.task)}</span> },
                {
                  header: "Examples",
                  align: "right",
                  className: "whitespace-nowrap",
                  cell: (r) => `${formatNumber(r.approved_examples)} of ${formatNumber(r.needed)}`,
                },
                { header: "Businesses", align: "right", cell: (r) => formatNumber(r.businesses) },
                {
                  header: "Now",
                  cell: (r) =>
                    r.live_model ? (
                      <Badge tone="good">Our model does it</Badge>
                    ) : r.ready ? (
                      <Badge tone="accent">Enough to teach</Badge>
                    ) : (
                      <Badge>Not enough yet</Badge>
                    ),
                },
                {
                  header: "",
                  align: "right",
                  cell: (r) => (
                    <Button
                      size="sm"
                      variant={r.ready ? "primary" : "secondary"}
                      loading={build.isPending && busy === r.task}
                      disabled={build.isPending}
                      onClick={() => start(r)}
                    >
                      Collect examples
                    </Button>
                  ),
                },
              ]}
            />
          )}
        </Loaded>
      </Section>
      <Section
        title="Sets of examples"
        subtitle="The teaching itself happens on a rented machine, outside this product. Come back here with the model it made."
        flush
      >
        <Loaded query={sets}>
          {({ items }) => (
            <DataTable
              label="Sets of examples"
              rows={items}
              rowKey={(s) => s.id}
              empty={<EmptyState title="No set yet" body="Collect the examples for a kind of work, above." />}
              columns={[
                {
                  header: "Work",
                  cell: (s) => (
                    <span className="block">
                      <span className="block font-medium">{taskWord(s.task)}</span>
                      {s.built_at ? (
                        <span className="block text-[13px] font-normal text-muted-foreground">
                          {formatDateTime(s.built_at)}
                        </span>
                      ) : null}
                    </span>
                  ),
                },
                { header: "To teach with", align: "right", cell: (s) => formatNumber(s.train_count) },
                { header: "Kept for the check", align: "right", cell: (s) => formatNumber(s.holdout_count) },
                { header: "Businesses", align: "right", cell: (s) => formatNumber(s.businesses) },
                {
                  header: "",
                  align: "right",
                  cell: (s) => (
                    <Button size="sm" onClick={() => setAdding(s)}>
                      Add its model
                    </Button>
                  ),
                },
              ]}
            />
          )}
        </Loaded>
      </Section>
      <AddModel set={adding} onClose={() => setAdding(null)} />
    </div>
  );
}

function AddModel({ set, onClose }: { set: TrainingSet | null; onClose: () => void }) {
  const known = useApi<Models>(MODELS, { enabled: !!set });
  const [where, setWhere] = useState("");
  const [name, setName] = useState("");
  const hosts = known.data?.providers ?? [];
  const host = where || hosts[0] || "";
  const close = () => {
    setWhere("");
    setName("");
    onClose();
  };
  const save = useAction(
    () => api.post(MODELS, { task: set?.task, provider: host, model: name.trim(), training_set_id: set?.id }),
    { invalidate: [MODELS], success: "Added. Check it next, under Models.", onSuccess: close },
  );
  return (
    <FormSheet
      open={!!set}
      onClose={close}
      title="Add the model taught from this set"
      subtitle={set ? taskWord(set.task) : undefined}
      submit="Add model"
      pending={save.isPending}
      disabled={!host || !name.trim()}
      onSubmit={() => save.mutate()}
    >
      {set ? (
        <div className="rounded-xl bg-muted px-4 py-2">
          <Facts
            rows={[
              ["File to teach with", <Path key="t" text={set.train_key} />],
              ["File for the check", <Path key="h" text={set.holdout_key} />],
            ]}
          />
          <p className="pb-2 text-[13px] text-muted-foreground">
            Whoever teaches the model finds both in our file store, under these names.
          </p>
        </div>
      ) : null}
      <Field label="Where the model runs" hint="Only the places this server can reach are listed.">
        {(id) => (
          <Select id={id} value={host} onChange={(e) => setWhere(e.target.value)}>
            {hosts.map((h) => (
              <option key={h} value={h}>
                {hostWord(h)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Its name there" hint="Exactly as that place calls it.">
        {(id) => <Input id={id} required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}

const Path = ({ text }: { text: string }) => <span className="font-mono text-xs break-all select-all">{text}</span>;
