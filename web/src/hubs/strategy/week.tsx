/** What matters most this week, in order, and a short note on how the week went. */

import { Coffee, Sun } from "lucide-react";
import { Loaded, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Badge, EmptyState } from "@/components/ui";
import { bpath, useApi } from "@/lib/queries";
import { Careful } from "./careful";
import { decisionPath, Go, herePath, hubPath, mistakePath, partPath } from "./parts";
import type { Agenda, AgendaItem, Coach } from "./types";
import { movesWord, partName } from "./words";

/** The one next step for an item, from where the item came from. */
function next(bid: string, item: AgendaItem): { to: string; label: string } | null {
  const [from = "", rest = ""] = item.key.split(/:(.*)/s);
  const cards = item.decision_ids?.length ?? 0;
  if (cards) {
    const first = decisionPath(bid, item.decision_ids?.[0] as string);
    return { to: first, label: cards === 1 ? "Answer the card" : "Answer the oldest card" };
  }
  if (from === "risk") return { to: hubPath(bid, "risks"), label: "See what could go wrong" };
  if (from === "objective") return { to: herePath(bid, rest), label: "Open the target" };
  if (from === "changed") return { to: hubPath(bid, "score"), label: "See what changed" };
  if (from === "incident") return { to: mistakePath(bid, rest), label: "Look at the mistake" };
  if (item.link?.startsWith("/")) return { to: `/b/${bid}${item.link}`, label: "Take a look" };
  const home = partPath(bid, item.owner);
  return home ? { to: home, label: `Open ${partName(item.owner)}` } : null;
}

function carried(weeks: number): string {
  return weeks === 1 ? "Also on last week's list" : `On the list for ${weeks + 1} weeks`;
}

export function AgendaList({ bid, items }: { bid: string; items: AgendaItem[] }) {
  return (
    <ol className="divide-y divide-border">
      {items.map((item) => {
        const go = next(bid, item);
        return (
          <li key={item.key} className="flex gap-3.5 px-5 py-4">
            <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-muted text-[13px] font-semibold tabular text-foreground/80">
              {item.rank}
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium break-words">{item.title}</p>
              {item.why ? <p className="mt-0.5 text-sm text-foreground/80 break-words">{item.why}</p> : null}
              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                {item.needs_founder ? <Badge tone="warning">Needs you</Badge> : null}
                <Badge>{partName(item.owner)}</Badge>
                {item.moves ? <Badge>{movesWord(item.moves)}</Badge> : null}
                {item.carried_weeks ? <Badge tone="warning">{carried(item.carried_weeks)}</Badge> : null}
              </div>
              <CardHere
                bid={bid}
                id={item.decision_ids?.[0]}
                className="mt-2.5"
                otherwise={go ? <Go to={go.to}>{go.label}</Go> : null}
              />
              {go && !item.decision_ids?.length ? (
                <p className="mt-2 text-sm">
                  <Go to={go.to}>{go.label}</Go>
                </p>
              ) : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function thingsText(n: number): string {
  return n === 1 ? "One thing for this week" : `${n} things for this week`;
}

export function WeekTab({ bid }: { bid: string }) {
  const agenda = useApi<Agenda>(bpath(bid, "/ceo/agenda"));
  const coach = useApi<Coach>(bpath(bid, "/brain/coach"));
  return (
    <>
      <Careful bid={bid} />
      <div className="grid items-start gap-x-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Loaded query={agenda} rows={3}>
          {(a) => (
            <Section
              title={a.items.length ? thingsText(a.items.length) : "Nothing needs your week"}
              subtitle="The most important first, from everything each part of the business reports."
              flush
            >
              {a.items.length ? (
                <AgendaList bid={bid} items={a.items} />
              ) : (
                <EmptyState
                  icon={<Sun className="size-5" aria-hidden />}
                  title="Every part of the business is on track"
                  body="When something slips, waits too long or goes wrong, it shows here with who looks after it."
                />
              )}
            </Section>
          )}
        </Loaded>
        <Loaded query={coach} rows={2}>
          {(c) => (
            <Section title="Your week, in short" subtitle="Written from the week's records">
              <ul className="space-y-2 text-sm">
                {c.lines.map((l) => (
                  <li key={l}>{l}</li>
                ))}
              </ul>
              {c.meaning.length ? (
                <div className="mt-4 rounded-xl bg-muted px-4 py-3">
                  <p className="flex items-center gap-1.5 text-[13px] font-medium text-foreground/80">
                    <Coffee className="size-4" aria-hidden />
                    What it means
                  </p>
                  <ul className="mt-1.5 space-y-1.5 text-sm">
                    {c.meaning.map((l) => (
                      <li key={l}>{l}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <p className="mt-4 text-sm">
                <Go to={hubPath(bid, "weeks")}>See past weeks</Go>
              </p>
            </Section>
          )}
        </Loaded>
      </div>
    </>
  );
}
