/** Our models and what each may do next: be checked, put to work, or stopped. */
import { Cpu } from "lucide-react";
import { useEffect, useState } from "react";
import { DataTable, Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatNumber, formatPercent, sentence } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import type { Model, Models } from "./types";
import { hostWord, MODELS, taskWord } from "./words";

const STATUS: Record<string, { word: string; tone: "good" | "accent" | "neutral" }> = {
  candidate: { word: "Not checked yet", tone: "neutral" },
  evaluated: { word: "Checked", tone: "accent" },
  live: { word: "At work", tone: "good" },
  retired: { word: "Stopped", tone: "neutral" },
};
const LOOK = 60_000; // how long to keep looking for a check's result before the button comes back

export function ModelsTab() {
  const [checking, setChecking] = useState<{ id: string; was: string } | null>(null);
  const query = useApi<Models>(MODELS, { refetchInterval: checking ? 3000 : undefined });
  const now = query.data?.items.find((m) => m.id === checking?.id);
  const print = (m: Model) => `${m.status} ${m.pass_rate} ${m.checked}`;
  useEffect(() => {
    if (checking && now && print(now) !== checking.was) setChecking(null);
  });
  useEffect(() => {
    if (!checking) return;
    const t = setTimeout(() => setChecking(null), LOOK);
    return () => clearTimeout(t);
  }, [checking]);

  const check = useAction((m: Model) => api.post(`${MODELS}/${m.id}/evaluate`), {
    success: "The check has started. The result shows here when it is done.",
  });
  const promote = useAction((m: Model) => api.post(`${MODELS}/${m.id}/promote`), {
    invalidate: [MODELS],
    success: "At work. New work of this kind goes to it within a minute.",
  });
  const retire = useAction((m: Model) => api.post(`${MODELS}/${m.id}/retire`), {
    invalidate: [MODELS],
    success: "Stopped",
  });
  const busy = check.isPending || promote.isPending || retire.isPending;

  return (
    <Loaded query={query}>
      {(data) => {
        const live = (m: Model) => data.items.find((x) => x.task === m.task && x.status === "live" && x.id !== m.id);
        const enough = (m: Model) => m.pass_rate != null && m.pass_rate >= data.pass_rate_needed;
        const start = (m: Model) => check.mutate(m, { onSuccess: () => setChecking({ id: m.id, was: print(m) }) });
        const work = async (m: Model) => {
          const before = live(m);
          const sure = await ask({
            title: `Put ${m.model} to work?`,
            body: `From now on it answers “${taskWord(m.task)}” first, for every business that uses our AI. ${
              before ? `It takes over from ${before.model}, which stops.` : "Until now a rented model did this."
            } Its answers are still checked.`,
            confirmLabel: "Put it to work",
          });
          if (sure) promote.mutate(m);
        };
        const stop = async (m: Model) => {
          const sure = await ask({
            title: `Stop ${m.model}?`,
            body:
              m.status === "live"
                ? `“${taskWord(m.task)}” goes back to a rented model for every business. To use this one again you would add and check it anew.`
                : "It stays in the list as stopped. To use it later you would add and check it anew.",
            confirmLabel: "Stop it",
            destructive: true,
          });
          if (sure) retire.mutate(m);
        };
        return (
          <Section
            title="Models"
            subtitle={`One may start work once it agrees with approved work at least ${formatPercent(data.pass_rate_needed, 0)} of the time.`}
            flush
          >
            <DataTable
              label="Models"
              rows={data.items}
              rowKey={(m) => m.id}
              empty={
                <EmptyState
                  icon={<Cpu className="size-6" />}
                  title="No model of our own yet"
                  body="Collect examples under “What we can teach”, have a model taught from them, then add it there."
                />
              }
              columns={[
                {
                  header: "Model",
                  cell: (m) => (
                    <span className="block">
                      <span className="block font-medium break-all">{m.model}</span>
                      <span className="block text-[13px] font-normal text-muted-foreground">
                        {hostWord(m.provider)}
                      </span>
                    </span>
                  ),
                },
                { header: "Work", cell: (m) => taskWord(m.task) },
                {
                  header: "Agreed with approved work",
                  cell: (m) =>
                    m.pass_rate == null ? (
                      <span className="text-muted-foreground">Not checked</span>
                    ) : (
                      <span className={enough(m) ? undefined : "text-warning"}>
                        {formatPercent(m.pass_rate, 0)} of {formatNumber(m.checked)}
                      </span>
                    ),
                },
                {
                  header: "Now",
                  cell: (m) => {
                    if (checking?.id === m.id) return <Badge tone="accent">Being checked</Badge>;
                    if (m.status === "evaluated" && !enough(m)) return <Badge tone="warning">Not good enough</Badge>;
                    const s = STATUS[m.status] ?? { word: sentence(m.status), tone: "neutral" as const };
                    return (
                      <span className="block">
                        <Badge tone={s.tone}>{s.word}</Badge>
                        {m.status === "live" && m.promoted_at ? (
                          <span className="mt-1 block text-xs text-muted-foreground">
                            Since {formatDate(m.promoted_at)}
                          </span>
                        ) : null}
                      </span>
                    );
                  },
                },
                {
                  header: "",
                  align: "right",
                  cell: (m) =>
                    m.status === "retired" ? null : (
                      <span className="inline-flex flex-wrap justify-end gap-2">
                        {m.status !== "live" ? (
                          <Button size="sm" disabled={busy || checking?.id === m.id} onClick={() => start(m)}>
                            {m.pass_rate == null ? "Check it" : "Check again"}
                          </Button>
                        ) : null}
                        {m.status === "evaluated" && enough(m) ? (
                          <Button size="sm" variant="primary" disabled={busy} onClick={() => work(m)}>
                            Put to work
                          </Button>
                        ) : null}
                        <Button size="sm" variant="ghost" disabled={busy} onClick={() => stop(m)}>
                          Stop
                        </Button>
                      </span>
                    ),
                },
              ]}
            />
          </Section>
        );
      }}
    </Loaded>
  );
}
