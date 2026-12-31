/** One record: what it says, what it belongs to, what hangs on it, and what happened to it. */
import { Facts, Loaded, Section } from "@/components/kit";
import { OwnOn } from "@/components/own/on";
import { PageHeader } from "@/components/ui";
import { bpath, useApi } from "@/lib/queries";
import { BackLink, Go, homeOf, hubPath, plainValue, Status, useWords } from "./parts";
import { Happened, LinkedIn, LinkedOut, LooksAfter, MoneyPath } from "./shared";
import type { ObjectView } from "./types";
import { manyCalled, oneCalled, propertyWord } from "./words";

const LONG = 140;
/** Decisions have a card of their own. */
const apart = <T extends { kind: string }>(links: T[]): T[] => links.filter((l) => l.kind !== "decision");
export function ThingFacts({ view }: { view: ObjectView }) {
  const held = view.properties.find((p) => p.name === "currency")?.value;
  const own = typeof held === "string" ? held : null; // amounts inside a list (an invoice's lines) are in it too
  const facts = view.properties
    .filter((p) => p.type !== "link" && p.type !== "reference" && p.name !== "status")
    .map((p) => [p.name, plainValue(p.name, p.value, p.currency ?? own)] as const)
    .filter((f): f is readonly [string, string] => f[1] !== null);
  const short = facts.filter(([, v]) => v.length <= LONG && !v.includes("\n"));
  const long = facts.filter((f) => !short.includes(f));
  return (
    <Section title="What it says">
      <Facts rows={short.map(([k, v]) => [propertyWord(k), v])} />
      {long.map(([k, v]) => (
        <div key={k} className="mt-4">
          <p className="mb-1 text-[13px] text-muted-foreground">{propertyWord(k)}</p>
          <div className="max-h-72 overflow-y-auto rounded-xl bg-muted px-3.5 py-2.5 text-sm leading-relaxed break-words whitespace-pre-wrap">
            {v}
          </div>
        </div>
      ))}
    </Section>
  );
}

export function ThingPage({ bid, kind, id }: { bid: string; kind: string; id: string }) {
  const q = useApi<ObjectView>(bpath(bid, `/twin/objects/${encodeURIComponent(kind)}/${encodeURIComponent(id)}`));
  const words = useWords(bid);
  const home = homeOf(bid, kind, id);
  const state = q.data?.properties.find((p) => p.name === "status")?.value;
  return (
    <div>
      <BackLink
        to={hubPath(bid)}
        search={{ tab: "things", kind }}
        label={manyCalled(kind, q.data?.type ?? words.kind(kind))}
      />
      <Loaded query={q} rows={6}>
        {(v) => (
          <>
            <PageHeader
              title={v.name}
              subtitle={oneCalled(v.kind, v.type)}
              actions={
                <div className="flex flex-wrap items-center gap-3">
                  <Status value={typeof state === "string" ? state : null} />
                  {home ? <Go to={home.to}>Open it in {home.label}</Go> : null}
                </div>
              }
            />
            <MoneyPath bid={bid} view={v} />
            <div className="grid items-start gap-5 lg:grid-cols-2">
              <div className="min-w-0">
                <ThingFacts view={v} />
                <LooksAfter bid={bid} view={v} />
              </div>
              <div className="flex min-w-0 flex-col gap-5">
                <OwnOn bid={bid} kind={v.kind} id={v.id} name={v.name} />
                <LinkedOut bid={bid} links={apart(v.links.out)} />
                <LinkedIn bid={bid} of={{ kind: v.kind, id: v.id }} groups={apart(v.links.in)} />
                <div>
                  <Happened bid={bid} id={v.id} kind={v.kind} trace={v.trace} />
                </div>
              </div>
            </div>
          </>
        )}
      </Loaded>
    </div>
  );
}
