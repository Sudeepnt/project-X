/** One message to a person at a time: who goes first, and what waits behind it. */

import { Loaded, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { decisionPath, Go, useWho, useWords } from "./parts";
import type { Turns } from "./types";

export function TurnsTab({ bid }: { bid: string }) {
  const q = useApi<Turns>(bpath(bid, "/coordinator"));
  const words = useWords(bid);
  const { owner } = useWho(bid);
  const look = useAction(() => api.post<{ released: number; cycles: number }>(bpath(bid, "/coordinator/sweep"), {}), {
    invalidate: [bpath(bid, "/coordinator"), bpath(bid, "/decisions")],
    success: (r) =>
      r.released + r.cycles === 0
        ? "Checked. Everything that waits still has a reason to."
        : `Let go: ${formatNumber(r.released + r.cycles)}. You can decide on it now.`,
  });
  return (
    <Loaded query={q} rows={5}>
      {(d) => (
        <>
          <Section
            title="Waiting for something else first"
            subtitle="Two departments never write to the same person at the same moment"
            action={
              owner && d.waiting.length ? (
                <Button size="sm" loading={look.isPending} onClick={() => look.mutate()}>
                  Check them again
                </Button>
              ) : null
            }
          >
            {d.waiting.length ? (
              <ul className="divide-y divide-border">
                {d.waiting.map((w) => (
                  <li key={w.decision_id} className="py-3 text-sm first:pt-0 last:pb-0">
                    <Go to={decisionPath(bid, w.decision_id)}>{w.title}</Go>
                    <p className="mt-0.5 text-[13px] text-muted-foreground">
                      Waits until this is decided: <Go to={decisionPath(bid, w.waits_for)}>{w.waits_for_title}</Go>
                    </p>
                    <CardHere bid={bid} id={w.waits_for} className="mt-2" />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-foreground/80">Nothing is waiting behind anything else.</p>
            )}
          </Section>
          <Section title="Who goes first" subtitle="When more than one wants to write to the same person">
            <ol className="list-decimal space-y-1.5 ps-5 text-sm">
              {[...d.order]
                .sort((a, b) => a.rank - b.rank)
                .map((o) => (
                  <li key={o.action}>{words.action(o.action)}</li>
                ))}
            </ol>
            <p className="mt-3 text-[13px] text-muted-foreground">
              Nothing is dropped. What waits goes ahead when the one before it is decided, or after two days.
            </p>
          </Section>
        </>
      )}
    </Loaded>
  );
}
