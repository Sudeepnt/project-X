/**
 * What if: the one place for the simulation. Ask it anything in plain words, see what it thinks without being
 * asked, read every earlier question with its answer, change a campaign, and look at the working.
 */
import { useEffect, useState } from "react";
import { HubPage, Section } from "@/components/kit";
import { useNavigate, useSearch } from "@/lib/nav";
import { useBid } from "@/lib/queries";
import { AskPanel } from "@/sim/Ask";
import { Campaigns } from "@/sim/Campaigns";
import { type Asking, clientPlace, useAsk, useOpinions } from "@/sim/data";
import { QuestionHistory } from "@/sim/History";
import { Knows } from "@/sim/Knows";
import { OpinionsCard } from "@/sim/Opinions";
import type { OpinionAction } from "@/sim/types";
import { Working } from "@/sim/Working";
import { WorldOutside } from "@/sim/World";

export function WhatIf() {
  const bid = useBid();
  const place = clientPlace(bid);
  const search = useSearch({ strict: false }) as { q?: string; try?: string; item?: string };
  const navigate = useNavigate();
  /** Change the address in one go: the open tab, the question on show, and anything to clear. */
  const go = (change: Record<string, string | null>) =>
    navigate({
      to: ".",
      search: ((prev: Record<string, unknown>) => {
        const next = { ...prev };
        for (const [k, v] of Object.entries(change)) {
          if (v) next[k] = v;
          else delete next[k];
        }
        return next;
      }) as never,
      replace: true,
    });
  const [send, setSend] = useState<{ n: number; text: string }>();
  // A what-if from a button (an opinion, a campaign): asked from any tab, answered on the first one.
  const ask = useAsk(place, (q) => go({ tab: "ask", q: q.id, try: null }));
  const tryIt = (a: Asking) => {
    if (!ask.isPending) ask.mutate(a);
  };
  const tryOpinion = (a: OpinionAction) =>
    a.what ? tryIt({ text: a.ask ?? a.label ?? "", what: a.what }) : tryIt({ text: a.ask ?? "" });
  const again = (text: string) => {
    setSend({ n: Date.now(), text });
    go({ tab: "ask" });
  };

  // Arriving from the cockpit with ?try=<opinion>: run that opinion's what-if once, then drop it from the address.
  const opinions = useOpinions(search.try ? place : null);
  // biome-ignore lint/correctness/useExhaustiveDependencies: once per opinion to try, when the opinions arrive
  useEffect(() => {
    if (!search.try || !opinions.data) return;
    const action = opinions.data.opinions.find((o) => o.id === search.try)?.action;
    if (action && (action.what || action.ask)) tryOpinion(action);
    else go({ try: null });
  }, [search.try, opinions.data]);

  return (
    <HubPage
      title="What if"
      subtitle="Try a change on ten thousand possible futures before you make it. Every number comes from your own records, set beside what happens outside."
      tabs={[
        {
          id: "ask",
          label: "Ask",
          render: () => (
            <div className="space-y-5">
              <AskPanel
                place={place}
                open={search.q ?? null}
                onOpen={(id) => go({ q: id })}
                send={send}
                placeholder="What if we stop the Instagram campaign?"
              />
              <OpinionsCard place={place} onTry={tryOpinion} always />
            </div>
          ),
        },
        {
          id: "world",
          label: "World outside",
          render: () => <WorldOutside place={place} item={search.item} busy={ask.isPending} onTry={tryIt} />,
        },
        {
          id: "history",
          label: "Asked before",
          render: () => (
            <Section
              title="Asked before"
              subtitle="Every question and its answer, also the ones that could not be answered"
              flush
            >
              <QuestionHistory place={place} onAgain={again} />
            </Section>
          ),
        },
        {
          id: "campaigns",
          label: "Change a campaign",
          render: () => (
            <Section title="Change a campaign" subtitle="What each one brings, and what happens without it" flush>
              <Campaigns bid={bid} busy={ask.isPending} onTry={tryIt} />
            </Section>
          ),
        },
        { id: "knows", label: "What it knows", render: () => <Knows place={place} /> },
        { id: "working", label: "The working", render: () => <Working place={place} /> },
      ]}
    />
  );
}
