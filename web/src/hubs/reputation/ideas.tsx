/** What winning a customer costs, ready-made campaigns to start, and dates worth planning for. */
import { useState } from "react";
import { DataTable, Loaded, Section, Stat, Stats, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, platformLabel, Segmented, Select, Sheet } from "@/components/ui";
import { formatDay, formatMoney, formatNumber } from "@/lib/format";
import { gpath, useApi } from "@/lib/queries";
import { adsPath, contentPath, ideasPath, runningPath } from "./links";
import { CopyButton, Go, Note, useGo } from "./parts";
import type { ContentMeta, Economics, Idea } from "./types";
import { categoryWord, howOften, measureWord, runsWord } from "./words";

export function IdeasTab({ bid }: { bid: string }) {
  return (
    <>
      <Costs bid={bid} />
      <Library bid={bid} />
      <Dates bid={bid} />
    </>
  );
}

const once = (months: number | null): string => {
  if (months == null) return "Not known yet";
  if (months < 1) return "Less than a month";
  const n = Math.round(months);
  return n === 1 ? "1 month" : `${formatNumber(n)} months`;
};

function Costs({ bid }: { bid: string }) {
  const [days, setDays] = useState("90");
  const q = useApi<Economics>(gpath(bid, `/economics?days=${days}`));
  return (
    <Section
      title="What a new customer costs you"
      subtitle="Counts what you spent on ads. Your own time and other costs are not in it."
      action={
        <Segmented
          size="sm"
          value={days}
          onChange={setDays}
          options={[
            { value: "30", label: "30 days" },
            { value: "90", label: "90 days" },
            { value: "365", label: "A year" },
          ]}
        />
      }
    >
      <Loaded query={q} rows={2}>
        {(e) => {
          const nothing = !e.ad_spend_minor && !e.customers_won;
          if (nothing)
            return (
              <p className="text-sm text-foreground/80">
                No ad money was spent and no customer was won in this time, so there is nothing to work out yet.
              </p>
            );
          return (
            <>
              <Stats>
                <Stat
                  label="Spent on ads"
                  value={formatMoney(e.ad_spend_minor, e.currency)}
                  hint={<Go to={adsPath(bid)}>See your ads</Go>}
                />
                <Stat label="Customers won" value={formatNumber(e.customers_won)} hint="From everywhere" />
                <Stat
                  label="Each one cost"
                  value={
                    e.cost_to_win_blended_minor == null
                      ? "Not known yet"
                      : formatMoney(e.cost_to_win_blended_minor, e.currency)
                  }
                  hint="Ad money shared over all of them"
                />
                <Stat
                  label="Earned back in"
                  value={once(e.months_to_earn_back.retainer_months)}
                  hint="For a customer who pays every month"
                />
              </Stats>
              <p className="text-sm text-foreground/80">
                {e.paid_customers_won > 0 && e.cost_to_win_paid_minor != null
                  ? `${e.paid_customers_won === 1 ? "1 customer" : `${formatNumber(e.paid_customers_won)} customers`} came straight from ads, at ${formatMoney(e.cost_to_win_paid_minor, e.currency)} each.`
                  : e.ad_spend_minor > 0
                    ? "No customer in this time came straight from an ad, as far as your records show."
                    : "You spent nothing on ads in this time."}
              </p>
            </>
          );
        }}
      </Loaded>
    </Section>
  );
}

interface Offer {
  playbook: { key: string };
  blocked: string | null;
}
interface Offers {
  main: Offer | null;
  supporting: Offer[];
  others: Offer[];
  more?: Offer[];
}
type Start = { ok: true } | { ok: false; why: "running" | "gone" | "blocked"; words?: string };

/** Whether the Campaigns page would start it: say so here, instead of sending someone to look in vain. */
function canStart(i: Idea, offers?: Offers, running?: { playbook_key: string; status: string }[]): Start | null {
  if (!offers || !running) return null;
  if (running.some((c) => c.playbook_key === i.key && c.status === "active")) return { ok: false, why: "running" };
  const all = [offers.main, ...offers.supporting, ...offers.others, ...(offers.more ?? [])].filter((o) => o !== null);
  const found = all.find((o) => o.playbook.key === i.key);
  if (!found) return { ok: false, why: "gone" };
  return found.blocked ? { ok: false, why: "blocked", words: found.blocked } : { ok: true };
}

function Library({ bid }: { bid: string }) {
  const go = useGo();
  const q = useApi<{ categories: string[]; items: Idea[] }>(gpath(bid, "/campaigns/library"));
  const [kind, setKind] = useState("");
  const [open, setOpen] = useParam("idea");
  const [all, setAll] = useState(false);
  const one = q.data?.items.find((i) => i.key === open) ?? null;
  const offers = useApi<Offers>(open ? gpath(bid, "/campaigns/recommendations") : null);
  const running = useApi<{ items: { playbook_key: string; status: string }[] }>(open ? gpath(bid, "/campaigns") : null);
  const start = one ? canStart(one, offers.data, running.data?.items) : null;
  return (
    <Section
      title="Ready-made campaigns"
      subtitle="Look around here. You start one on the Campaigns page, and nothing goes out without your yes."
      action={
        <Select aria-label="What it is for" className="w-auto" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">For anything</option>
          {(q.data?.categories ?? []).map((c) => (
            <option key={c} value={c}>
              {categoryWord(c)}
            </option>
          ))}
        </Select>
      }
      flush
    >
      <Loaded query={q}>
        {(d) => (
          <DataTable
            label="Ready-made campaigns"
            rows={d.items.filter((i) => !kind || i.category === kind).slice(0, all || kind ? undefined : 8)}
            hasMore={!all && !kind && d.items.length > 8}
            onMore={() => setAll(true)}
            rowKey={(i) => i.key}
            onRowClick={(i) => setOpen(i.key)}
            empty={<EmptyState title="Nothing here" body="Pick another purpose." />}
            columns={[
              {
                header: "Campaign",
                cell: (i) => (
                  <span className="block max-w-md">
                    <span className="block font-medium break-words">{i.name}</span>
                    <span className="block text-[13px] break-words text-muted-foreground">{i.choose_when}</span>
                  </span>
                ),
              },
              { header: "For", cell: (i) => categoryWord(i.category) },
              { header: "Your part", cell: (i) => runsWord(i.runs) },
              { header: "Cost", cell: (i) => (i.paid ? "Needs ad money" : "No ad money") },
            ]}
          />
        )}
      </Loaded>
      <Sheet
        open={!!one}
        onOpenChange={(o) => !o && setOpen(null)}
        title={one?.name ?? ""}
        subtitle={one ? categoryWord(one.category) : undefined}
        footer={
          start?.ok ? (
            <Button
              variant="primary"
              onClick={() => go(`${ideasPath(bid)}&start=${encodeURIComponent(one?.key ?? "")}`)}
            >
              Start it in Campaigns
            </Button>
          ) : null
        }
      >
        {one ? <Detail bid={bid} i={one} start={start} /> : null}
      </Sheet>
    </Section>
  );
}

const Title = ({ children }: { children: string }) => (
  <h3 className="mb-1.5 text-[13px] font-medium text-foreground/80">{children}</h3>
);

function Detail({ bid, i, start }: { bid: string; i: Idea; start: Start | null }) {
  const often = Object.entries(i.frequency ?? {});
  return (
    <div className="space-y-5 text-sm">
      {start && !start.ok ? (
        <Note>
          {start.why === "running" ? (
            <>
              This one is running now. <Go to={runningPath(bid)}>See how it does</Go>
            </>
          ) : start.why === "blocked" ? (
            `You can't start this one yet. ${start.words}.`
          ) : (
            "This one is not offered right now."
          )}
        </Note>
      ) : null}
      <div>
        <Title>Choose it when</Title>
        <p className="text-sm">{i.choose_when}</p>
      </div>
      <div>
        <Title>What happens</Title>
        <ol className="list-decimal space-y-1.5 ps-5">
          {i.steps.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
      </div>
      <div>
        <Title>Your part</Title>
        <p>{runsWord(i.runs)}.</p>
        {i.approval_note ? <p className="mt-1 text-foreground/80">{i.approval_note}</p> : null}
      </div>
      {i.channels.length ? (
        <div>
          <Title>Where it runs</Title>
          <ul className="space-y-1">
            {i.channels.map((c) => {
              const f = often.find(([k]) => k === c)?.[1];
              return (
                <li key={c} className="flex justify-between gap-3">
                  <span>{platformLabel(c)}</span>
                  <span className="text-muted-foreground">{f ? howOften(f) : "As needed"}</span>
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
      {i.metrics.length ? (
        <div>
          <Title>What we watch</Title>
          <p className="flex flex-wrap gap-1.5">
            {i.metrics.map((m) => (
              <Badge key={m}>{measureWord(m)}</Badge>
            ))}
          </p>
        </div>
      ) : null}
      {i.paid ? (
        <Note>This one spends money on ads. You set the amount and approve it before anything is spent.</Note>
      ) : null}
    </div>
  );
}

function Dates({ bid }: { bid: string }) {
  const q = useApi<ContentMeta>(gpath(bid, "/content-meta"));
  return (
    <Section title="Dates and openings to use" subtitle="For your next post, email or talk.">
      <Loaded query={q} rows={2}>
        {(d) => (
          <div className="space-y-5">
            {d.moments.length ? (
              <ul className="divide-y divide-border text-sm">
                {d.moments.slice(0, 6).map((m) => (
                  <li key={`${m.date}-${m.name}`} className="flex flex-wrap justify-between gap-x-4 py-2">
                    <span className="min-w-0 break-words">{m.name}</span>
                    <span className="text-muted-foreground">{formatDay(m.date)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-foreground/80">No special dates in the next weeks.</p>
            )}
            <details>
              <summary className="cursor-pointer text-sm font-medium">
                Ways to open a post that make people read on
              </summary>
              <ul className="mt-3 divide-y divide-border">
                {d.hooks.map((h) => (
                  <li key={h.key} className="flex flex-wrap items-start justify-between gap-3 py-3 text-sm">
                    <div className="min-w-0 flex-1 basis-64">
                      <p className="font-medium">{h.label}</p>
                      <p className="text-foreground/80">{h.pattern}</p>
                      <p className="mt-1 text-muted-foreground">{h.example.replace("{topic}", "your topic")}</p>
                    </div>
                    <CopyButton text={h.example.replace("{topic}", "your topic")} label="Copy" done="Copied" />
                  </li>
                ))}
              </ul>
            </details>
            <p className="text-[13px] text-muted-foreground">
              <Go to={contentPath(bid)}>Write a post</Go>
            </p>
          </div>
        )}
      </Loaded>
    </Section>
  );
}
