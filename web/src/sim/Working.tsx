/**
 * The working behind the opinions: the goal as things are, the next three months, and the opinions that were
 * replaced with how each held up once its date had passed.
 */
import { History } from "lucide-react";
import { Loaded, LoadedList, Section } from "@/components/kit";
import { Badge, Button, EmptyState } from "@/components/ui";
import { formatDay } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { type Place, useEarlierOpinions } from "./data";
import { outcomeWord, trustWord } from "./words";

interface Part {
  status?: string;
  note?: string;
  card?: { headline?: string; lines?: string[]; confidence?: { level?: string; reasons?: string[] } };
}
interface Defaults {
  goal_odds?: Part;
  forecast?: Part;
  cheapest_change?: { status?: string; text?: string };
}

function Worked({ part }: { part: Part | undefined }) {
  const card = part?.card;
  if (!card?.headline) return <p className="text-sm text-muted-foreground">{part?.note ?? "Nothing to show yet."}</p>;
  const trust = trustWord(card.confidence?.level);
  return (
    <div className="space-y-3">
      <p className="break-words text-[16px] leading-snug">{card.headline}</p>
      <ul className="space-y-1.5 text-sm text-foreground/80">
        {(card.lines ?? [])
          .slice(1)
          .filter((l) => !l.startsWith("How far to trust"))
          .map((l) => (
            <li key={l} className="break-words">
              {l}
            </li>
          ))}
      </ul>
      {trust ? (
        <div>
          <Badge tone={trust.tone}>{trust.label}</Badge>
          <ul className="mt-2 space-y-1 text-[13px] text-muted-foreground">
            {(card.confidence?.reasons ?? []).slice(0, 2).map((r) => (
              <li key={r} className="break-words">
                {r}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function Earlier({ place }: { place: Place }) {
  const list = useEarlierOpinions(place);
  return (
    <LoadedList list={list} rows={2}>
      {(rows) =>
        rows.length ? (
          <>
            <ul>
              {rows.map((o) => {
                const outcome = outcomeWord(o.outcome);
                return (
                  <li key={o.id} className="border-t border-border px-5 py-3.5 first:border-t-0">
                    <p className="break-words text-sm">{o.say}</p>
                    <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                      {o.as_of ? <span>Said on {formatDay(o.as_of)}</span> : null}
                      {outcome ? <Badge tone={outcome.tone}>{outcome.label}</Badge> : null}
                      {o.outcome === "open" && o.check_on ? (
                        <span>To be checked on {formatDay(o.check_on)}</span>
                      ) : null}
                    </p>
                    {o.outcome_note ? (
                      <p className="mt-1 break-words text-[13px] text-foreground/80">{o.outcome_note}</p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
            {list.hasMore ? (
              <div className="border-t border-border px-5 py-3">
                <Button size="sm" variant="ghost" loading={list.loadingMore} onClick={() => list.more()}>
                  Show more
                </Button>
              </div>
            ) : null}
          </>
        ) : (
          <EmptyState
            icon={<History className="size-6" />}
            title="No earlier opinions yet"
            body="When the numbers change, a new opinion takes the place of the old one. The old one is kept here and, once its date has passed, marked as held up or not."
          />
        )
      }
    </LoadedList>
  );
}

export function Working({ place }: { place: Place }) {
  const query = useApi<Defaults>(bpath(place.bid, "/strategy/engine/defaults"));
  return (
    <>
      <Loaded query={query} rows={3}>
        {(data) => (
          <div className="grid items-start gap-5 lg:grid-cols-2">
            <Section title="Your goal, as things are">
              <Worked part={data.goal_odds} />
              {data.cheapest_change?.status === "ok" && data.cheapest_change.text ? (
                <p className="mt-4 rounded-xl bg-accent p-3.5 text-sm">{data.cheapest_change.text}</p>
              ) : null}
            </Section>
            <Section title="The next three months">
              <Worked part={data.forecast} />
            </Section>
          </div>
        )}
      </Loaded>
      <Section title="Earlier opinions" subtitle="What the simulation said before, and how it turned out" flush>
        <Earlier place={place} />
      </Section>
    </>
  );
}
