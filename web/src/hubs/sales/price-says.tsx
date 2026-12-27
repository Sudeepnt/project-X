/** What the business's own closed deals say about price. Its numbers only: nothing here picks a price for anyone. */
import { useState } from "react";
import { Loaded, Section } from "@/components/kit";
import { Select } from "@/components/ui";
import { formatMoney, formatPercent } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { spath } from "./data";
import { Bar, Note } from "./parts";
import type { PriceGuide, Suggestion } from "./types";
import { DEAL_TYPES, moveWord } from "./words";

/** Fewer closed deals than this and a share "won" reads as a finding when it is luck. */
const ENOUGH = 8;
const won = (n: number, of: number) => `${n} of ${of} won`;

function bandName(b: PriceGuide["bands"][number], n: number, of: number, currency: string): string {
  if (b.from_minor && n === of - 1) return `${formatMoney(b.from_minor, currency)} or more`;
  if (!b.from_minor) return `Under ${formatMoney(b.to_minor, currency)}`;
  return `${formatMoney(b.from_minor, currency)} to ${formatMoney(b.to_minor, currency)}`;
}

export function PriceSays({ bid, currency }: { bid: string; currency: string }) {
  const [type, setType] = useState("");
  const opinion = useApi<Suggestion>(bpath(bid, "/strategy/pricing/suggestion"));
  const guide = useApi<PriceGuide>(spath(bid, `/price-guide${type ? `?deal_type=${encodeURIComponent(type)}` : ""}`));
  return (
    <Section
      title="What your deals say about price"
      subtitle="From the deals you won and lost in the last year. It is a guide for you; no customer is ever given a price from it."
    >
      <Loaded query={opinion} rows={1}>
        {(o) => (
          <Note className="mb-4">
            <span className="block font-medium text-foreground">{moveWord(o.move)}</span>
            {o.why}
          </Note>
        )}
      </Loaded>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <label htmlFor="price-kind" className="text-sm text-foreground/80">
          Look at
        </label>
        <Select id="price-kind" className="w-60 max-w-full" value={type} onChange={(e) => setType(e.target.value)}>
          <option value="">All kinds of sale</option>
          {DEAL_TYPES.map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </Select>
      </div>
      <Loaded query={guide} rows={2}>
        {(g) =>
          g.deals ? (
            <div className="space-y-4 text-sm">
              {g.median_won_minor ? (
                <p>
                  A deal you win is usually worth{" "}
                  <span className="font-semibold tabular">{formatMoney(g.median_won_minor, currency)}</span>.{" "}
                  {g.won_range_minor ? (
                    <span className="text-foreground/80">
                      {`Half of them fall between ${formatMoney(g.won_range_minor[0], currency)} and ${formatMoney(g.won_range_minor[1], currency)}.`}
                    </span>
                  ) : null}
                </p>
              ) : (
                <p>None of these were won.</p>
              )}
              {g.deals >= ENOUGH ? (
                <ul className="space-y-3">
                  {g.bands.map((b, n) => (
                    <li key={b.from_minor}>
                      <div className="mb-1 flex flex-wrap items-baseline justify-between gap-x-4 text-sm">
                        <span className="tabular">{bandName(b, n, g.bands.length, currency)}</span>
                        <span className="text-muted-foreground tabular">
                          {`${formatPercent(b.win_rate, 0)}, ${won(Math.round(b.win_rate * b.deals), b.deals)}`}
                        </span>
                      </div>
                      <Bar share={b.win_rate} />
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-[13px] text-muted-foreground">
                  {g.deals === 1
                    ? "Only 1 closed deal so far. With 8 or more you see how often you win at each price."
                    : `Only ${g.deals} closed deals so far. With ${ENOUGH} or more you see how often you win at each price.`}
                </p>
              )}
            </div>
          ) : (
            <p className="text-sm text-foreground/80">No deals with a value were closed in the last year.</p>
          )
        }
      </Loaded>
    </Section>
  );
}
