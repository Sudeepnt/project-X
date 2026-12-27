/** For each kind of job: the free way, the stronger AI way, and a person who does it for you. */
import { useState } from "react";
import { Loaded, Section } from "@/components/kit";
import { Badge, Card } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Go, useWho } from "./parts";
import type { Job, Ways } from "./types";
import { styleMeans, styleWord, wayWord } from "./words";

/** The screen where each job is started. */
const WHERE: Record<string, [area: string, tab?: string]> = {
  logo: ["website", "look"],
  brand_kit: ["brand"],
  website: ["website", "site"],
  landing_page: ["website", "campaigns"],
  content: ["content"],
  post_pictures: ["content"],
  getting_paid: ["money"],
  email: ["ask", "mail"],
  ads: ["ads"],
  legal_pages: ["legal", "policies"],
  contracts: ["legal", "contracts"],
  bookkeeping: ["books"],
  tax_filing: ["books", "tax"],
  payroll: ["people", "pay"],
  support: ["work", "questions"],
};

function JobCard({ bid, job }: { bid: string; job: Job }) {
  const place = WHERE[job.key];
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[16px] font-semibold">{job.title}</h2>
        {place ? (
          <Go to={areaPath(bid, place[0])} search={place[1] ? { tab: place[1] } : {}}>
            Start it
          </Go>
        ) : null}
      </div>
      <ul className={cn("mt-3 grid gap-3", job.options.length > 2 ? "md:grid-cols-3" : "md:grid-cols-2")}>
        {job.options.map((o) => (
          <li
            key={o.way}
            className={cn("rounded-xl p-3.5 ring-1", o.way === job.suggested ? "ring-ring" : "ring-border")}
          >
            <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              {wayWord(o.way)}
              {o.way === job.suggested ? <Badge tone="accent">Suggested</Badge> : null}
            </p>
            <p className="mt-1 text-sm font-medium">{o.title}</p>
            <p className="mt-0.5 text-[13px] text-foreground/80">{o.what_you_get}</p>
            <p className="mt-2 text-[13px] text-muted-foreground">
              {o.cost}. {o.time}.
            </p>
            {o.way === "human" ? (
              <p className="mt-2 text-[13px]">
                <Go to={areaPath(bid, "experts")} search={{ tab: "ask" }}>
                  Ask a professional
                </Go>
              </p>
            ) : null}
          </li>
        ))}
      </ul>
      {job.notes ? <p className="mt-3 text-[13px] text-muted-foreground">{job.notes}</p> : null}
    </Card>
  );
}

export function WaysTab({ bid }: { bid: string }) {
  const { owner } = useWho(bid);
  const q = useApi<Ways>(bpath(bid, "/ways"));
  const [picked, setPicked] = useState<string | null>(null); // shows at once, before the list is read again
  const save = useAction((style: string) => api.put(bpath(bid, "/money-style"), { style }), {
    invalidate: [bpath(bid, "/ways")],
    success: "Saved. The suggestions below follow it.",
  });
  return (
    <Loaded query={q} rows={6}>
      {(d) => (
        <>
          <Section title="How do you like to spend?" subtitle="This decides which way is suggested first">
            <div role="radiogroup" aria-label="How you like to spend" className="grid gap-2 sm:grid-cols-3">
              {d.styles.map((s) => (
                <label
                  key={s}
                  className={cn(
                    "flex items-start gap-3 rounded-xl px-3.5 py-2.5 ring-1",
                    owner ? "cursor-pointer" : "",
                    (picked ?? d.money_style) === s ? "bg-accent ring-ring" : "ring-border",
                  )}
                >
                  <input
                    type="radio"
                    name="style"
                    className="mt-1 size-4 accent-primary"
                    checked={(picked ?? d.money_style) === s}
                    disabled={!owner}
                    onChange={() => {
                      setPicked(s);
                      save.mutate(s, { onError: () => setPicked(null) });
                    }}
                  />
                  <span>
                    <span className="block text-sm font-medium">{styleWord(s)}</span>
                    <span className="block text-[13px] text-foreground/80">{styleMeans(s)}</span>
                  </span>
                </label>
              ))}
            </div>
            {owner ? null : <p className="mt-3 text-[13px] text-muted-foreground">Only an owner can change this.</p>}
          </Section>
          <div className="space-y-4">
            {d.items.map((j) => (
              <JobCard key={j.key} bid={bid} job={j} />
            ))}
          </div>
        </>
      )}
    </Loaded>
  );
}
