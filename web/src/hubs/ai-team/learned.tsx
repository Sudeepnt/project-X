/** Lessons the AI drew from its own wins and misses. Nothing is used before a yes. */

import { GraduationCap } from "lucide-react";
import { Loaded, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, Switch } from "@/components/ui";
import { api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { formatDate, formatNumber } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Go, hubPath, Pill, useWho } from "./parts";
import type { Lessons } from "./types";
import { lessonsWord } from "./words";

function Card({ bid, v }: { bid: string; v: Lessons }) {
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Go to={hubPath(bid, v.pack)} className="text-sm font-medium hover:underline">
          {v.pack_title}
        </Go>
        <Pill word={lessonsWord(v.status)} />
      </div>
      <ul className="mt-1.5 list-disc space-y-1 ps-5 text-sm">
        {v.lessons.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
      <p className="mt-1.5 text-[13px] text-muted-foreground">
        {v.tested.decisions ? `Drawn from ${formatNumber(v.tested.decisions)} pieces of past work. ` : ""}
        {v.shipped_at ? `In use from ${formatDate(v.shipped_at)}. ` : ""}
      </p>
      {v.status === "proposed" ? <CardHere bid={bid} id={v.decision_id} read className="mt-2.5" /> : null}
    </li>
  );
}

export function LearnedTab({ bid }: { bid: string }) {
  const { owner } = useWho(bid);
  const q = useApi<{ in_force: Lessons[]; waiting_for_a_yes: Lessons[] }>(bpath(bid, "/playbooks"));
  const look = useAction(() => api.post<{ proposed: number }>(bpath(bid, "/playbooks/run"), {}), {
    invalidate: [bpath(bid, "/playbooks"), bpath(bid, "/decisions")],
    success: (r) =>
      r.proposed > 0
        ? "There are new lessons. They wait for your yes."
        : "Nothing new to learn yet. A lesson needs the same mistake more than once.",
  });
  return (
    <>
      <Section
        title="What they learned"
        subtitle="Once a week the AI looks back at its work: what you changed, turned down or undid"
        action={
          owner ? (
            <Button size="sm" loading={look.isPending} onClick={() => look.mutate()}>
              Look back now
            </Button>
          ) : null
        }
        flush
      >
        <Loaded query={q} rows={3}>
          {({ in_force, waiting_for_a_yes }) => {
            const all = [...waiting_for_a_yes, ...in_force];
            return all.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {all.map((v) => (
                  <Card key={v.id} bid={bid} v={v} />
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<GraduationCap className="size-5" />}
                title="No lessons yet"
                body="They come after some weeks of work, and none is used before you say yes to it."
              />
            );
          }}
        </Loaded>
      </Section>
      <Sharing bid={bid} owner={owner} />
    </>
  );
}

function Sharing({ bid, owner }: { bid: string; owner: boolean }) {
  const path = bpath(bid, "/learning");
  const q = useApi<{ share_for_training: boolean }>(path);
  const save = useAction((share: boolean) => api.put(path, { share_for_training: share }), {
    invalidate: [path],
    success: "Saved",
  });
  return (
    <Section title={`Help ${BRAND.name} get better`}>
      <Loaded query={q} rows={1}>
        {(d) => (
          <div className="flex items-start justify-between gap-5">
            <p className="max-w-xl text-sm text-foreground/80">
              Let us learn from the AI's work here, so it gets better for everyone. This is off unless you switch it on,
              and you can switch it off again at any time.
              {owner ? "" : " Only an owner can change this."}
            </p>
            <Switch
              checked={d.share_for_training}
              disabled={!owner || save.isPending}
              label="Let us learn from the AI's work here"
              onCheckedChange={(v) => save.mutate(v)}
            />
          </div>
        )}
      </Loaded>
    </Section>
  );
}
