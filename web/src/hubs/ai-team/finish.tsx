/** The dozen paths work takes through a business, and whether each one really finishes. */
import { Check, X } from "lucide-react";
import { Loaded } from "@/components/kit";
import { Badge, Card } from "@/components/ui";
import { formatNumber } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { Go, hubPath, useWords } from "./parts";
import type { Loop } from "./types";
import { checkWord } from "./words";

export function FinishTab({ bid }: { bid: string }) {
  const q = useApi<{ items: Loop[]; closed: number; of: number }>(bpath(bid, "/loops"));
  const words = useWords(bid);
  return (
    <Loaded query={q} rows={6}>
      {(d) => (
        <>
          <p className="mb-4 max-w-2xl text-sm text-foreground/80">
            Work only counts when it ends in a result you can see. {d.closed} of {d.of} kinds of work run from start to
            finish without a gap.
          </p>
          <div className="grid gap-4 lg:grid-cols-2">
            {d.items.map((l) => (
              <Card key={l.key} className="p-5">
                <div className="flex items-start justify-between gap-3">
                  <h2 className="text-[16px] font-semibold">{l.title}</h2>
                  <Badge tone={l.closed ? "good" : "warning"}>{l.closed ? "Nothing missing" : "Has a gap"}</Badge>
                </div>
                <dl className="mt-2 space-y-1 text-sm">
                  <div>
                    <dt className="inline text-muted-foreground">Starts when: </dt>
                    <dd className="inline">{l.starts_when}.</dd>
                  </div>
                  <div>
                    <dt className="inline text-muted-foreground">Is finished when: </dt>
                    <dd className="inline">{l.closed_when}.</dd>
                  </div>
                </dl>
                <p className="mt-2 text-sm text-foreground/80">
                  {l.outcomes_30d > 0
                    ? `Results in the last 30 days: ${formatNumber(l.outcomes_30d)}.`
                    : "No results in the last 30 days."}{" "}
                  {l.unproven_30d > 0 ? `Said to be done, with no result yet: ${formatNumber(l.unproven_30d)}.` : ""}
                </p>
                <ul className="mt-3 space-y-1 text-[13px]">
                  {Object.entries(l.checks).map(([k, ok]) => (
                    <li key={k} className="flex items-center gap-2">
                      {ok ? (
                        <Check className="size-4 shrink-0 text-success" aria-label="Yes" />
                      ) : (
                        <X className="size-4 shrink-0 text-warning" aria-label="Not yet" />
                      )}
                      <span className={ok ? "text-foreground/80" : ""}>{checkWord(k)}</span>
                    </li>
                  ))}
                </ul>
                <details className="mt-3 text-[13px]">
                  <summary className="cursor-pointer font-medium text-link">Skills that do this work</summary>
                  <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1.5">
                    {l.packs.map((p) => (
                      <Go key={p} to={hubPath(bid, p)}>
                        {words.skill(p)}
                      </Go>
                    ))}
                  </p>
                </details>
              </Card>
            ))}
          </div>
        </>
      )}
    </Loaded>
  );
}
