/** Free or paid: for each job, the ways to get it done, what each costs, and which one is suggested first. */
import { useState } from "react";
import { Loaded, Section, useParam } from "@/components/kit";
import { Badge, Button, Segmented, Sheet } from "@/components/ui";
import { areaById, areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import { GoPath, OwnerOnly, useIsOwner } from "./parts";
import type { Way, Ways } from "./types";
import { departmentWord } from "./words";

const STYLES: { value: string; label: string; says: string }[] = [
  { value: "save", label: "Spend little", says: "The free way is suggested first, everywhere there is one." },
  {
    value: "balanced",
    label: "In between",
    says: "Free for everyday things, and a paid way where it clearly matters.",
  },
  { value: "best", label: "Best result", says: "The strongest way is suggested first, even when it costs something." },
];
const HOW: Record<string, string> = { free: "Free", advanced: "Stronger AI", human: "A person does it" };

/** Where a job is really done: the hub or older page that has it, when this product has one on screen. */
const PLACES: Record<string, [string, string?]> = {
  logo: ["website", "look"],
  brand_kit: ["brand"],
  website: ["website", "site"],
  landing_page: ["website", "campaigns"],
  content: ["content"],
  post_pictures: ["content"],
  getting_paid: ["money"],
  email: ["inbox"],
  ads: ["ads"],
  legal_pages: ["legal"],
  contracts: ["legal"],
  bookkeeping: ["books"],
  tax_filing: ["books", "tax"],
  payroll: ["people"],
  support: ["inbox"],
};

export function WaysTab({ bid }: { bid: string }) {
  const ways = useApi<Ways>(bpath(bid, "/ways"));
  const owner = useIsOwner(bid);
  const [open, setOpen] = useParam("way");
  const save = useAction((style: string) => api.put(bpath(bid, "/money-style"), { style }), {
    invalidate: [bpath(bid, "/ways"), bpath(bid, "/money-style")],
    success: "Saved",
  });
  return (
    <Loaded query={ways} rows={5}>
      {(d) => {
        const style = save.isPending ? save.variables : d.money_style;
        const departments = [...new Set(d.items.map((w) => w.department))];
        return (
          <>
            <Section
              title="How do you like to spend?"
              subtitle="This only changes what is suggested first. Nothing that costs money starts without your yes."
            >
              {owner ? (
                <Segmented
                  value={style}
                  onChange={(v) => save.mutate(v)}
                  options={STYLES.map(({ value, label }) => ({ value, label }))}
                />
              ) : (
                <>
                  <p className="text-sm font-medium">{STYLES.find((s) => s.value === style)?.label ?? style}</p>
                  <OwnerOnly />
                </>
              )}
              <p className="mt-3 text-sm text-foreground/80">{STYLES.find((s) => s.value === style)?.says}</p>
            </Section>
            <Section
              title="Ways to get each job done"
              subtitle="There is a free way wherever that is possible. Prices for people come from the person who does it."
              flush
            >
              {departments.map((m) => (
                <div key={m} className="border-t border-border pt-3 pb-1">
                  <h3 className="px-5 text-[13px] font-semibold text-foreground/80">{departmentWord(m)}</h3>
                  <ul>
                    {d.items
                      .filter((w) => w.department === m)
                      .map((w) => {
                        const first = w.options.find((o) => o.suggested) ?? w.options[0];
                        return (
                          <li key={w.key} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-2.5">
                            <div className="min-w-0 flex-1 basis-60">
                              <p className="text-sm">{w.title}</p>
                              {first ? (
                                <p className="text-[13px] text-muted-foreground">
                                  Suggested: {first.title}. {first.cost}
                                </p>
                              ) : null}
                            </div>
                            <Button size="sm" onClick={() => setOpen(w.key)}>
                              {w.options.length === 1 ? "See it" : `Compare ${w.options.length} ways`}
                              <span className="sr-only">: {w.title}</span>
                            </Button>
                          </li>
                        );
                      })}
                  </ul>
                </div>
              ))}
            </Section>
            {open ? <WaySheet bid={bid} job={open} onClose={() => setOpen(null)} /> : null}
          </>
        );
      }}
    </Loaded>
  );
}

function WaySheet({ bid, job, onClose }: { bid: string; job: string; onClose: () => void }) {
  const way = useApi<Way>(bpath(bid, `/ways/${job}`));
  const [place, tab] = PLACES[job] ?? [];
  const [asked] = useState(() => areaById("experts"));
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={way.data?.title ?? "One moment"}
      subtitle="The ways to get this done"
    >
      <Loaded query={way} rows={3}>
        {(w) => (
          <div className="space-y-4">
            {w.options.map((o) => (
              <div key={o.way} className="rounded-xl p-4 ring-1 ring-border">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{o.title}</span>
                  {o.suggested ? <Badge tone="accent">Suggested for you</Badge> : null}
                  <Badge>{HOW[o.way] ?? o.way}</Badge>
                </div>
                <p className="mt-2 text-sm text-foreground/80">{o.what_you_get}</p>
                <p className="mt-2 text-sm">
                  {o.cost}
                  {o.time ? <span className="text-muted-foreground">. {o.time}</span> : null}
                </p>
                {o.way === "human" && asked ? (
                  <p className="mt-2 text-sm">
                    <GoPath path={areaPath(bid, "experts", "ask")}>Ask for a price</GoPath>
                  </p>
                ) : null}
              </div>
            ))}
            {w.notes ? <p className="text-sm text-foreground/80">{w.notes}</p> : null}
            {place && areaById(place) ? (
              <p className="text-sm">
                <GoPath path={areaPath(bid, place, tab)}>Go to {areaById(place)?.title}</GoPath> to start the others.
              </p>
            ) : null}
          </div>
        )}
      </Loaded>
    </Sheet>
  );
}
