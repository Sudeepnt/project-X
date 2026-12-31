/** How the business hangs together: the way from customer to money, what affects what, and what links to what. */
import { ArrowLeft, ArrowRight, ChevronRight, Map as MapSign } from "lucide-react";
import { useState } from "react";
import { Loaded, Section, useParam } from "@/components/kit";
import { MapEditor } from "@/components/map/editor";
import { ownPath, useOwnMap } from "@/components/own/data";
import { Button, Field, Select } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { formatNumber } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { Go, hubPath, useWords } from "./parts";
import type { Kind, ObjectTypes, Ontology } from "./types";
import { manyCalled, movesWord } from "./words";

export function ConnectsTab({ bid }: { bid: string }) {
  const map = useApi<Ontology>(bpath(bid, "/twin/ontology"));
  const kinds = useApi<{ items: Kind[] }>(bpath(bid, "/twin/kinds")).data?.items;
  const words = useWords(bid);
  const mine = useOwnMap(bid).data;
  const [editing, setEditing] = useParam("map");
  if (editing && mine?.may_edit_map) {
    return (
      <>
        <Button
          variant="ghost"
          size="sm"
          className="mb-3 -ms-2"
          icon={<ArrowLeft className="size-4 rtl:rotate-180" />}
          onClick={() => setEditing(null)}
        >
          How it connects
        </Button>
        <MapEditor
          base={bpath(bid, "/map/edit")}
          side="client"
          bid={bid}
          refresh={[bpath(bid, "/map"), bpath(bid, "/twin")]}
          showVersions={editing === "versions"}
        />
      </>
    );
  }
  return (
    <Loaded query={map} rows={6}>
      {(m) => (
        <>
          {mine?.kinds.length || mine?.may_edit_map ? (
            <Section
              title="What is yours"
              subtitle="Things only your business works with, beside what comes with Project X"
              action={
                mine.may_edit_map ? (
                  <Button size="sm" icon={<MapSign className="size-4" />} onClick={() => setEditing("edit")}>
                    Change the map
                  </Button>
                ) : null
              }
            >
              {mine.kinds.length ? (
                <ul className="flex flex-wrap gap-2">
                  {mine.kinds.map((k) => (
                    <li key={k.key}>
                      <Go
                        to={ownPath(bid)}
                        search={{ kind: k.key }}
                        className="flex items-baseline gap-3 rounded-xl bg-muted px-4 py-2.5 text-sm font-medium hover:bg-accent hover:text-link"
                      >
                        {k.many}
                        <span className="text-muted-foreground tabular">{formatNumber(k.count)}</span>
                      </Go>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground">
                  Nothing yet. A law firm adds cases and hearings, a studio its briefs and review rounds. The Project X
                  team can do it with you.
                </p>
              )}
            </Section>
          ) : null}
          <Section title="From a customer to money" subtitle="Every sale walks this way. The numbers are yours, now.">
            <ol className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
              {m.cash_loop.map((kind, i) => {
                const k = kinds?.find((x) => x.kind === kind);
                return (
                  <li key={kind} className="flex items-center gap-2">
                    {i ? (
                      <ChevronRight
                        className="hidden size-4 text-muted-foreground sm:block rtl:rotate-180"
                        aria-hidden
                      />
                    ) : null}
                    <Go
                      to={hubPath(bid)}
                      search={{ tab: "things", kind }}
                      className="flex flex-1 items-baseline justify-between gap-3 rounded-xl bg-muted px-4 py-2.5 text-sm font-medium hover:bg-accent hover:text-link sm:flex-none"
                    >
                      {manyCalled(kind, words.kind(kind))}
                      <span className="text-muted-foreground tabular">{k ? formatNumber(k.count) : ""}</span>
                    </Go>
                  </li>
                );
              })}
            </ol>
          </Section>
          <Section title="What affects what" subtitle="When something changes in one place, this is where you feel it">
            <div className="grid gap-x-8 gap-y-6 lg:grid-cols-3">
              {[...new Set(m.effects.map((e) => e.moves))].map((moves) => (
                <div key={moves}>
                  <h3 className="mb-2 text-sm font-semibold">{movesWord(moves)}</h3>
                  <ul className="space-y-3 text-sm">
                    {m.effects
                      .filter((e) => e.moves === moves)
                      .map((e) => (
                        <li key={e.cause + e.effect}>
                          {e.cause}
                          <span className="mt-0.5 flex items-start gap-1.5 text-foreground/80">
                            <ArrowRight
                              className="mt-0.5 size-4 shrink-0 text-muted-foreground rtl:rotate-180"
                              aria-label="So"
                            />
                            {e.effect}
                          </span>
                        </li>
                      ))}
                  </ul>
                </div>
              ))}
            </div>
          </Section>
          <OneKindsLinks bid={bid} />
        </>
      )}
    </Loaded>
  );
}

function OneKindsLinks({ bid }: { bid: string }) {
  const q = useApi<ObjectTypes>(bpath(bid, "/twin/objects"));
  const words = useWords(bid);
  const [kind, setKind] = useState("client");
  const list = (title: string, kinds: string[], none: string) => (
    <div>
      <h3 className="mb-2 text-sm font-semibold">{title}</h3>
      {kinds.length ? (
        <ul className="flex flex-wrap gap-2">
          {[...new Set(kinds)].map((k) => (
            <li key={k}>
              <button
                type="button"
                onClick={() => setKind(k)}
                className="rounded-full bg-muted px-3 py-1 text-[13px] hover:bg-accent hover:text-link"
              >
                {manyCalled(k, words.kind(k))}
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">{none}</p>
      )}
    </div>
  );
  return (
    <Section title="What is linked to what" subtitle="Pick a kind of thing, then walk from one to the next">
      <Loaded query={q} rows={3}>
        {({ types }) => {
          const t = types.find((x) => x.kind === kind) ?? types[0];
          if (!t) return null;
          return (
            <div className="space-y-5">
              <Field label="Kind of thing" className="max-w-sm">
                {(id) => (
                  <Select id={id} value={t.kind} onChange={(e) => setKind(e.target.value)}>
                    {[...types]
                      .map((x) => ({ kind: x.kind, name: manyCalled(x.kind, x.title) }))
                      .sort((a, b) => a.name.localeCompare(b.name))
                      .map((x) => (
                        <option key={x.kind} value={x.kind}>
                          {x.name}
                        </option>
                      ))}
                  </Select>
                )}
              </Field>
              <p className="text-sm text-foreground/80">
                {t.what}{" "}
                <Go to={hubPath(bid)} search={{ tab: "things", kind: t.kind }}>
                  See yours
                </Go>
              </p>
              {list(
                "Belongs to",
                t.links.map((l) => l.to),
                "Nothing: it stands on its own.",
              )}
              {list(
                "What hangs on it",
                t.linked_from.map((l) => l.kind),
                "Nothing yet.",
              )}
              {t.packs.length ? (
                <div>
                  <h3 className="mb-2 text-sm font-semibold">AI skills that work on it</h3>
                  <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
                    {t.packs.map((p) => (
                      <Go key={p} to={`${areaPath(bid, "ai-team")}/${encodeURIComponent(p)}`}>
                        {words.skill(p)}
                      </Go>
                    ))}
                  </p>
                </div>
              ) : null}
            </div>
          );
        }}
      </Loaded>
    </Section>
  );
}
