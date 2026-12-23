/** What if: ask the simulation a question in plain words, or change one campaign, and see it beside today. */
import { Telescope } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, Input, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney, formatNumber, formatPercent, timeAgo } from "@/lib/format";
import { bpath, useAction, useApi, useBid } from "@/lib/queries";
import { LoadError, Loading } from "./system";

interface Run {
  status?: string;
  reply?: string;
  card?: {
    headline: string;
    lines: string[];
    goals: { text: string }[];
    changes: { text: string }[];
    confidence: { level: string; reasons: string[] };
  };
  compared?: {
    typical: Record<string, { before: number; after: number }>;
    goals: { kind: string; label: string; before: number; after: number }[];
  };
  data?: unknown;
}
interface Defaults {
  currency: string;
  goal_odds: Run & { note?: string };
  forecast: Run;
  cheapest_change: { status: string; text: string };
}
interface Source {
  key: string;
  kind: "campaign" | "channel";
  name: string;
  contacts: number;
  share: number;
  new_contacts_a_week: number | null;
  spend_per_month_minor: number;
  cost_per_lead_minor: number | null;
  data: "none" | "thin" | "measured";
}

const NAMES: Record<string, string> = {
  leads: "New contacts",
  new_subscribers: "New subscribers",
  new_leads: "New leads",
  revenue: "Revenue",
  profit: "Profit",
};
const TRUST: Record<string, { label: string; tone: "good" | "accent" | "warning" | "neutral" }> = {
  high: { label: "Trust this", tone: "good" },
  medium: { label: "A fair guide", tone: "accent" },
  low: { label: "A rough guide", tone: "warning" },
  none: { label: "Not enough yet", tone: "neutral" },
};
const IDEAS = [
  "What if we get 30% more leads?",
  "What if we raise prices 10%?",
  "Can we reach 100 new leads in 3 months?",
];

function Answer({ run, currency }: { run: Run; currency: string }) {
  if (run.status === "asked") return <p className="px-5 pb-5 text-[15px]">{run.reply}</p>;
  const card = run.card;
  if (!card) return null;
  const rows = Object.entries(run.compared?.typical ?? {});
  const skip = "Compared with carrying on as now";
  const trust = TRUST[card.confidence.level] ?? { label: "Not enough yet", tone: "neutral" as const };
  const say = (k: string, v: number) =>
    k === "revenue" || k === "profit" ? formatMoney(Math.round(v), currency) : formatNumber(v);
  return (
    <div className="space-y-5 px-5 pb-5">
      <p className="text-[17px] leading-snug tracking-[-0.01em]">{card.headline}</p>
      {rows.length || run.compared?.goals.length ? (
        <table className="w-full text-[14px]">
          <thead>
            <tr className="text-left text-[12.5px] text-muted">
              <th className="pb-1.5 font-medium">Typically</th>
              <th className="pb-1.5 text-right font-medium">As now</th>
              <th className="pb-1.5 text-right font-medium">With the change</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([k, v]) => (
              <tr key={k} className="border-t border-hairline">
                <td className="py-2">{NAMES[k] ?? k}</td>
                <td className="tabular py-2 text-right text-muted">{say(k, v.before)}</td>
                <td className="tabular py-2 text-right font-medium">{say(k, v.after)}</td>
              </tr>
            ))}
            {run.compared?.goals.map((g) => (
              <tr key={g.kind + g.label} className="border-t border-hairline">
                <td className="py-2">Chance of “{g.label || NAMES[g.kind]}”</td>
                <td className="tabular py-2 text-right text-muted">{formatPercent(g.before, 0)}</td>
                <td className="tabular py-2 text-right font-medium">{formatPercent(g.after, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      <ul className="space-y-1.5 text-[14px] text-text-2">
        {card.lines
          .slice(1)
          .filter((l) => !l.startsWith(skip) && !l.startsWith("How far to trust"))
          .map((l) => (
            <li key={l}>{l}</li>
          ))}
      </ul>
      <div>
        <Badge tone={trust.tone}>{trust.label}</Badge>
        {card.confidence.reasons.length ? (
          <ul className="mt-2 space-y-1 text-[13px] text-muted">
            {card.confidence.reasons.slice(0, 2).map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        ) : null}
      </div>
    </div>
  );
}

export function WhatIf() {
  const bid = useBid();
  const base = bpath(bid, "/strategy/engine");
  const { data, error, refetch } = useApi<Defaults>(`${base}/defaults`);
  const { data: sources } = useApi<{ currency: string; items: Source[] }>(`${base}/campaigns`);
  const { data: past } = useApi<{ items: { id: string; asked: string; summary: string; created_at: string }[] }>(
    bpath(bid, "/strategy/simulations"),
  );
  const [text, setText] = useState("");
  const [asked, setAsked] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [money, setMoney] = useState<Record<string, string>>({});
  const opts = { invalidate: [bpath(bid, "/strategy/simulations")], onSuccess: setRun };
  const ask = useAction((q: string) => api.post<Run>(`${base}/ask`, { text: q }), opts);
  const change = useAction((c: object) => api.post<Run>(`${base}/campaigns/what-if`, { changes: [c] }), opts);
  const put = (q: string) => {
    setText(q);
    setAsked(q);
    ask.mutate(q);
  };
  const alter = (s: Source, words: string, c: object) => {
    setAsked(`${words} ${s.name}`);
    change.mutate({ source: s.key, ...c });
  };
  const currency = data?.currency ?? "USD";
  const busy = ask.isPending || change.isPending;
  const measured = (sources?.items ?? []).filter((s) => s.data !== "none");
  return (
    <div>
      <PageHeader
        title="What if"
        subtitle="Try a change on ten thousand possible futures before you make it. The numbers come from your own records."
      />
      <form
        className="mb-3 flex gap-2"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          if (text.trim().length > 2) put(text.trim());
        }}
      >
        <Input
          aria-label="Your question"
          className="h-12 text-[16px]"
          placeholder="What if we stop the Instagram campaign?"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Button type="submit" variant="primary" size="lg" className="h-12" loading={ask.isPending}>
          Ask
        </Button>
      </form>
      <div className="mb-6 flex flex-wrap gap-1.5">
        {IDEAS.map((i) => (
          <button
            key={i}
            type="button"
            onClick={() => put(i)}
            className="rounded-full bg-fill-2 px-3 py-1.5 text-[13px] text-text-2 hover:bg-fill hover:text-text"
          >
            {i}
          </button>
        ))}
      </div>
      {error ? (
        <LoadError error={error} retry={refetch} />
      ) : !data ? (
        <Loading />
      ) : (
        <div className="grid items-start gap-5 lg:grid-cols-[1fr_340px]">
          <div className="space-y-5">
            {busy || run ? (
              <Card aria-live="polite">
                <CardHeader title={asked || "Your question"} />
                {busy ? (
                  <p className="px-5 pb-5 text-[14px] text-muted">Running the futures…</p>
                ) : run ? (
                  <Answer run={run} currency={currency} />
                ) : null}
              </Card>
            ) : null}
            <Card>
              <CardHeader title="Your goal, as things are" />
              {data.goal_odds.status === "no_goal" ? (
                <p className="px-5 pb-5 text-[14px] text-muted">{data.goal_odds.note}</p>
              ) : (
                <Answer run={data.goal_odds} currency={currency} />
              )}
              {data.cheapest_change.status === "ok" ? (
                <div className="px-5 pb-5">
                  <p className="rounded-[12px] bg-accent-soft p-3.5 text-[14px]">{data.cheapest_change.text}</p>
                </div>
              ) : null}
            </Card>
            <Card>
              <CardHeader title="The next three months" />
              <Answer run={data.forecast} currency={currency} />
            </Card>
          </div>
          <div className="space-y-5">
            <Card>
              <CardHeader title="Change a campaign" subtitle="What each one brings, and what happens without it" />
              {measured.length ? (
                <ul className="px-5 pb-5">
                  {measured.map((s) => (
                    <li key={s.key} className="border-t border-hairline py-3.5 first:border-t-0 first:pt-0">
                      <div className="flex items-baseline justify-between gap-3">
                        <span className="truncate text-[14px] font-medium">{s.name}</span>
                        <span className="tabular text-[13px] text-muted">
                          {formatPercent(s.share, 0)} of new contacts
                        </span>
                      </div>
                      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-fill-2">
                        <div
                          className="h-full rounded-full bg-accent-fill"
                          style={{ width: `${Math.round(s.share * 100)}%` }}
                        />
                      </div>
                      {s.cost_per_lead_minor ? (
                        <p className="mt-1.5 text-[12.5px] text-muted">
                          {formatMoney(s.spend_per_month_minor, currency)} a month,{" "}
                          {formatMoney(s.cost_per_lead_minor, currency)} for each lead
                        </p>
                      ) : null}
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        <Button size="sm" disabled={busy} onClick={() => alter(s, "Stop", { scale: 0 })}>
                          Stop
                        </Button>
                        <Button size="sm" disabled={busy} onClick={() => alter(s, "Halve", { scale: 0.5 })}>
                          Halve
                        </Button>
                        <Button size="sm" disabled={busy} onClick={() => alter(s, "Double", { scale: 2 })}>
                          Double
                        </Button>
                      </div>
                      {s.cost_per_lead_minor ? (
                        <form
                          className="mt-2 flex gap-1.5"
                          onSubmit={(e) => {
                            e.preventDefault();
                            alter(s, `${currency} ${money[s.key]} more a month on`, {
                              extra_spend_monthly_minor: Math.round(Number(money[s.key]) * 100),
                            });
                          }}
                        >
                          <Input
                            className="h-8 text-[13px]"
                            type="number"
                            min="1"
                            required
                            aria-label={`More money a month for ${s.name}`}
                            placeholder={`${currency} more a month`}
                            value={money[s.key] ?? ""}
                            onChange={(e) => setMoney({ ...money, [s.key]: e.target.value })}
                          />
                          <Button size="sm" type="submit" disabled={busy}>
                            Try
                          </Button>
                        </form>
                      ) : null}
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState
                  icon={<Telescope className="size-6" />}
                  title="Nothing measured yet"
                  body="Once campaigns bring in contacts, you can try changing them here."
                />
              )}
            </Card>
            {past?.items.length ? (
              <Card>
                <CardHeader title="Asked before" />
                <ul className="px-5 pb-5">
                  {past.items.slice(0, 6).map((p) => (
                    <li key={p.id} className="py-1.5 text-[13.5px]">
                      <span className="line-clamp-1">{p.asked || p.summary}</span>
                      <span className="text-[12px] text-muted">{timeAgo(p.created_at)}</span>
                    </li>
                  ))}
                </ul>
              </Card>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
