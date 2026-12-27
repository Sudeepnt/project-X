import { Link, useNavigate, useParams, useSearch } from "@tanstack/react-router";
import {
  ArrowLeft,
  Banknote,
  ExternalLink,
  FileBarChart,
  Handshake,
  Megaphone,
  RefreshCw,
  UserPlus,
} from "lucide-react";
import { type ReactNode, useState } from "react";
import { Bars, LineChart, NumberCard, StatTile } from "@/components/charts";
import { type Column, DataTable } from "@/components/kit";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  Delta,
  EmptyState,
  PageHeader,
  PlatformMark,
  platformLabel,
  Segmented,
  Switch,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatCompact, formatDate, formatMoney, formatNumber, formatPercent, sentence } from "@/lib/format";
import { gpath, useAction, useApi, useBid, useCurrency } from "@/lib/queries";
import { LoadError, Loading } from "./system";

interface Day {
  date: string;
  contacts: number;
  customers: number;
  revenue_minor: number;
  posts: number;
  reach: number;
}
interface Overview {
  numbers: {
    revenue?: { value_minor: number; previous_minor: number };
    customers?: number;
    new_leads_30d?: number;
    new_subscribers_30d?: number;
    new_customers_30d?: number;
    churn?: { rate: number };
  };
  series: Day[];
  /** The same number of days just before. */
  before?: Day[];
  channels: {
    platform: string;
    posts: number;
    reach: number;
    engagements: number;
    engagement_rate: number;
    clicks: number;
    leads: number;
    customers: number;
  }[];
  links: { clicks: number };
  referrals: number;
  compute: { micro_usd: number; calls: number };
}
interface Attribution {
  campaigns: {
    campaign_id: string;
    name: string;
    first_touch_leads: number;
    last_touch_leads: number;
    revenue_minor: number;
  }[];
}
interface PatternRow {
  key: string;
  n: number;
  score: number;
  mean: number;
}
interface ContentReport {
  leaderboard: {
    post_id: string;
    content_id: string;
    title: string;
    platform: string;
    url: string | null;
    score: number;
    metrics: Record<string, number>;
    hook_type: string | null;
    pillar: string;
    published_at: string;
  }[];
  patterns: Record<string, PatternRow[]>;
}
interface ReportRow {
  id: string;
  kind: string;
  period_start: string;
  period_end: string;
  headline: string;
}

type Metric = "revenue_minor" | "contacts" | "customers" | "reach";

/** Four numbers against the time before; the picked one is drawn below, with last time as the dashed line. */
function Trends({ data, currency, days }: { data: Overview; currency: string; days: string }) {
  const [metric, setMetric] = useState<Metric>("revenue_minor");
  const money = (v: number) => formatMoney(v, currency, { compact: true });
  const metrics: { key: Metric; label: string; icon: ReactNode; format: (v: number) => string }[] = [
    { key: "revenue_minor", label: "Revenue", icon: <Banknote />, format: money },
    { key: "contacts", label: "New contacts", icon: <UserPlus />, format: formatNumber },
    { key: "customers", label: "New customers", icon: <Handshake />, format: formatNumber },
    { key: "reach", label: "People reached", icon: <Megaphone />, format: formatCompact },
  ];
  const before = data.before ?? [];
  const sum = (rows: Day[], k: Metric) => rows.reduce((s, r) => s + Number(r[k]), 0);
  const moved = (k: Metric) => {
    const [now, was] = [sum(data.series, k), sum(before, k)];
    if (!was || now === was) return null;
    const change = Math.abs(now - was) / was;
    // "Up 4,900%" says less than "from 1 to 50", which the line under the number says already.
    return change >= 10 ? null : { value: formatPercent(change, 0), good: now >= was };
  };
  const shown = metrics.find((m) => m.key === metric) ?? (metrics[0] as (typeof metrics)[number]);
  const total = sum(data.series, shown.key);
  const change = moved(shown.key);
  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {metrics.map((m) => (
          <NumberCard
            key={m.key}
            label={m.label}
            value={m.format(sum(data.series, m.key))}
            delta={moved(m.key)}
            icon={m.icon}
            foot={
              <>
                <span className="font-medium text-foreground tabular">{m.format(sum(before, m.key))}</span> the {days}{" "}
                days before
              </>
            }
            picked={m.key === metric}
            onPick={() => setMetric(m.key)}
          />
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Card className="p-4 sm:p-5">
          <h2 className="text-[13px] text-muted-foreground">{shown.label}</h2>
          <p className="mt-0.5 mb-4 flex flex-wrap items-center gap-x-2 text-2xl leading-8 font-semibold tracking-[-0.02em] tabular">
            {shown.format(total)}
            {change ? <Delta up={change.good}>{change.value}</Delta> : null}
            <span className="text-[13px] font-normal tracking-normal text-muted-foreground">in {days} days</span>
          </p>
          <LineChart
            height={300}
            labels={data.series.map((s) => s.date)}
            formatLabel={(l) => formatDate(l)}
            format={shown.format}
            series={[
              { key: "now", label: "Now", values: data.series.map((r) => Number(r[shown.key])), area: true },
              ...(before.length
                ? [
                    {
                      key: "before",
                      label: `The ${days} days before`,
                      values: before.map((r) => Number(r[shown.key])),
                      color: "var(--muted-foreground)",
                      dashed: true,
                    },
                  ]
                : []),
            ]}
          />
        </Card>
        <Sources rows={data.channels} />
      </div>
    </>
  );
}

const SOURCES = [
  { value: "leads", label: "Leads" },
  { value: "reach", label: "Reach" },
  { value: "clicks", label: "Clicks" },
] as const;

/** Which channel brings what, longest first. */
function Sources({ rows }: { rows: Overview["channels"] }) {
  const [by, setBy] = useState<(typeof SOURCES)[number]["value"]>("leads");
  const sorted = rows
    .filter((r) => r[by] > 0)
    .sort((a, b) => b[by] - a[by])
    .slice(0, 6);
  const total = rows.reduce((s, r) => s + r[by], 0);
  return (
    <Card className="flex flex-col p-4 sm:p-5">
      <h2 className="text-[13px] text-muted-foreground">Where it comes from</h2>
      <p className="mt-0.5 text-2xl leading-8 font-semibold tracking-[-0.02em] tabular">
        {formatCompact(total)}{" "}
        <span className="text-[13px] font-normal tracking-normal text-muted-foreground">
          {SOURCES.find((s) => s.value === by)?.label.toLowerCase()} from your channels
        </span>
      </p>
      <Segmented value={by} onChange={setBy} options={[...SOURCES]} size="sm" className="mt-4 mb-4 self-start" />
      {sorted.length ? (
        <Bars
          format={formatNumber}
          rows={sorted.map((r) => ({
            label: (
              <>
                <PlatformMark platform={r.platform} size={18} />
                {platformLabel(r.platform)}
              </>
            ),
            value: r[by],
          }))}
        />
      ) : (
        <p className="my-auto py-6 text-center text-[13px] text-muted-foreground">
          Nothing to count yet. Numbers arrive a few hours after posts go out.
        </p>
      )}
    </Card>
  );
}

function ChannelTable({ rows }: { rows: Overview["channels"] }) {
  const num = (
    header: string,
    cell: (r: Overview["channels"][number]) => string,
  ): Column<Overview["channels"][number]> => ({
    header,
    align: "right",
    cell,
  });
  return (
    <DataTable
      label="Channels and what they brought"
      rows={rows}
      rowKey={(r) => r.platform}
      columns={[
        {
          header: "Channel",
          cell: (r) => (
            <span className="flex items-center gap-2 font-medium">
              <PlatformMark platform={r.platform} size={20} />
              {platformLabel(r.platform)}
            </span>
          ),
        },
        num("Posts", (r) => formatNumber(r.posts)),
        num("Reach", (r) => formatCompact(r.reach)),
        num("Engagement", (r) => formatPercent(r.engagement_rate)),
        num("Clicks", (r) => formatNumber(r.clicks)),
        num("Leads", (r) => formatNumber(r.leads)),
        num("Customers", (r) => formatNumber(r.customers)),
      ]}
      empty={<EmptyState title="No channel data yet" body="Numbers arrive a few hours after posts go out." />}
    />
  );
}

const PATTERN_LABELS: Record<string, string> = {
  hook_type: "Hooks",
  theme: "Themes",
  format: "Formats",
  platform: "Platforms",
  intent: "Value vs ask",
  hour: "Time of day",
  playbook: "Playbooks",
};

function Working({ bid, days }: { bid: string; days: number }) {
  const { data, isLoading, error } = useApi<ContentReport>(gpath(bid, `/analytics/content?days=${days}`));
  if (isLoading) return <Loading />;
  if (error) return <LoadError error={error} />;
  const groups = Object.entries(data!.patterns).filter(([, rows]) => rows.length);
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Top posts"
          subtitle="Scored against your own average for that platform, so small and big channels compare fairly."
        />
        {data!.leaderboard.length ? (
          <ol className="divide-y divide-border pb-2">
            {data!.leaderboard.slice(0, 10).map((p, i) => (
              <li key={p.post_id} className="flex items-center gap-3 px-5 py-2.5 text-[13px]">
                <span className="w-5 text-right text-muted-foreground tabular">{i + 1}</span>
                <PlatformMark platform={p.platform} size={20} />
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{p.title}</div>
                  <div className="text-xs text-muted-foreground">
                    {p.hook_type ? `${sentence(p.hook_type)} hook · ` : ""}
                    {sentence(p.pillar)} · {formatDate(p.published_at)}
                  </div>
                </div>
                <span className="hidden text-right text-xs text-muted-foreground tabular sm:block">
                  {formatCompact(p.metrics.reach ?? 0)} reach · {formatNumber(p.metrics.clicks ?? 0)} clicks
                </span>
                <span className="w-12 text-right font-semibold tabular">{p.score.toFixed(2)}</span>
                {p.url ? (
                  <a
                    href={p.url}
                    target="_blank"
                    rel="noreferrer"
                    aria-label="Open post"
                    className="text-muted-foreground hover:text-link"
                  >
                    <ExternalLink className="size-4" />
                  </a>
                ) : (
                  <span className="w-4" />
                )}
              </li>
            ))}
          </ol>
        ) : (
          <EmptyState title="No published posts in this period" />
        )}
      </Card>
      {groups.length ? (
        <div className="grid gap-4 md:grid-cols-2">
          {groups.map(([k, rows]) => (
            <Card key={k}>
              <CardHeader
                title={PATTERN_LABELS[k] ?? sentence(k)}
                subtitle="Average score. Used to plan what comes next."
              />
              <div className="px-5 pb-5">
                <Bars
                  format={(v) => v.toFixed(2)}
                  rows={rows.slice(0, 6).map((r) => ({
                    label: (
                      <>
                        {k === "platform" ? <PlatformMark platform={r.key} size={18} /> : null}
                        <span>{k === "hour" ? `${r.key}:00` : sentence(r.key)}</span>
                        <span className="text-muted-foreground">· {r.n}</span>
                      </>
                    ),
                    value: Math.max(r.mean, 0),
                    hint: `${r.n} posts, mean ${r.mean.toFixed(2)}`,
                  }))}
                />
              </div>
            </Card>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function Reports({ bid }: { bid: string }) {
  const { data, isLoading } = useApi<{ items: ReportRow[] }>(gpath(bid, "/analytics/reports"));
  const run = useAction(() => api.post(gpath(bid, "/analytics/reports/run")), {
    invalidate: [gpath(bid, "/analytics/reports")],
    success: "Writing this week's review",
  });
  return (
    <div>
      <div className="mb-4 flex justify-end">
        <Button icon={<RefreshCw className="size-4" />} onClick={() => run.mutate()} loading={run.isPending}>
          Write one now
        </Button>
      </div>
      {isLoading ? (
        <Loading />
      ) : !data?.items.length ? (
        <Card>
          <EmptyState
            icon={<FileBarChart className="size-6" />}
            title="No reviews yet"
            body="Every Monday you get a plain-language review of the week: what worked, what didn't, what changes next."
          />
        </Card>
      ) : (
        <Card className="divide-y divide-border overflow-hidden">
          {data.items.map((r) => (
            <Link
              key={r.id}
              to={`/b/${bid}/analytics/reports/${r.id}` as string}
              className="block px-5 py-3.5 hover:bg-muted"
            >
              <div className="text-xs text-muted-foreground">
                {sentence(r.kind)} · {formatDate(r.period_start)} – {formatDate(r.period_end)}
              </div>
              <div className="mt-0.5 line-clamp-2 text-sm font-medium">{r.headline}</div>
            </Link>
          ))}
        </Card>
      )}
    </div>
  );
}

interface BenchmarkItem {
  metric: string;
  platform: string | null;
  you: number | null;
  median: number;
  p25: number;
  p75: number;
  businesses: number;
}

const BENCH_LABEL: Record<string, string> = {
  engagement_rate: "Engagement rate",
  reach_per_post: "Reach per post",
  posts_per_week: "Posts per week",
  page_conversion: "Landing page conversion",
  cost_per_lead_usd: "Cost per lead (USD)",
};
const isRate = (m: string) => m === "engagement_rate" || m === "page_conversion";
const fmtBench = (m: string, v: number) =>
  isRate(m)
    ? formatPercent(v, 1)
    : m === "cost_per_lead_usd"
      ? `$${v.toFixed(2)}`
      : m === "posts_per_week"
        ? v.toFixed(1)
        : formatCompact(v);

function Benchmarks({ bid }: { bid: string }) {
  const { data, isLoading } = useApi<{
    sharing: boolean;
    min_businesses: number;
    business_model?: string;
    items: BenchmarkItem[];
  }>(gpath(bid, "/analytics/benchmarks"));
  const toggle = useAction((share: boolean) => api.put(gpath(bid, "/analytics/benchmarks"), { share }), {
    invalidate: [gpath(bid, "/analytics/benchmarks")],
    success: (r) =>
      (r as { sharing: boolean }).sharing
        ? "Thanks for sharing. Your figures join next week's benchmarks."
        : "Sharing off. Everything you shared was deleted.",
  });
  if (isLoading || !data) return <Loading />;
  return (
    <div className="space-y-6">
      <Card className="flex flex-wrap items-center justify-between gap-4 p-5">
        <div className="max-w-xl">
          <div className="text-sm font-semibold">Compare with similar businesses</div>
          <p className="mt-1 text-[13px] text-muted-foreground">
            Share anonymous weekly rates (engagement, reach per post, conversion) and see how you compare. No names,
            content or contacts are shared, and a figure only appears when at least {data.min_businesses} businesses
            contribute. Turning it off deletes what you shared.
          </p>
        </div>
        <Switch label="Share anonymous benchmarks" checked={data.sharing} onCheckedChange={(v) => toggle.mutate(v)} />
      </Card>
      {data.sharing ? (
        data.items.length ? (
          <Card>
            <CardHeader
              title={`Businesses like yours (${sentence(data.business_model ?? "")})`}
              subtitle="The bar is the middle half of businesses; the line is the median; the dot is you (last 4 weeks)."
            />
            <ul className="divide-y divide-border pb-2">
              {data.items.map((b) => {
                const hi = Math.max(b.p75, b.you ?? 0, b.median) * 1.25 || 1;
                const pos = (v: number) => `${Math.min((v / hi) * 100, 100)}%`;
                return (
                  <li
                    key={`${b.metric}${b.platform}`}
                    className="grid grid-cols-1 gap-2 px-5 py-3 sm:grid-cols-[220px_1fr_120px] sm:items-center"
                  >
                    <div className="flex items-center gap-2 text-[13px]">
                      {b.platform ? <PlatformMark platform={b.platform} size={18} /> : null}
                      <span className="font-medium">{BENCH_LABEL[b.metric] ?? sentence(b.metric)}</span>
                    </div>
                    <div
                      className="relative h-6"
                      role="img"
                      aria-label={`Middle half ${fmtBench(b.metric, b.p25)} to ${fmtBench(b.metric, b.p75)}, median ${fmtBench(b.metric, b.median)}${b.you != null ? `, you ${fmtBench(b.metric, b.you)}` : ""}`}
                    >
                      <div className="absolute inset-x-0 top-2.5 h-1 rounded-full bg-muted" />
                      <div
                        className="absolute top-1.5 h-3 rounded-full bg-[var(--chart-1)] opacity-25"
                        style={{ left: pos(b.p25), width: `calc(${pos(b.p75)} - ${pos(b.p25)})` }}
                      />
                      <div className="absolute top-0.5 h-5 w-0.5 bg-foreground/80" style={{ left: pos(b.median) }} />
                      {b.you != null ? (
                        <div
                          className="absolute top-1 size-4 -translate-x-1/2 rounded-full border-2 border-card bg-[var(--chart-1)] shadow"
                          style={{ left: pos(b.you) }}
                        />
                      ) : null}
                    </div>
                    <div className="text-right text-xs tabular">
                      <div className="font-medium text-foreground">
                        {b.you != null ? fmtBench(b.metric, b.you) : "—"}{" "}
                        <span className="font-normal text-muted-foreground">you</span>
                      </div>
                      <div className="text-muted-foreground">
                        {fmtBench(b.metric, b.median)} median · {b.businesses}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          </Card>
        ) : (
          <Card>
            <EmptyState
              title="Not enough businesses yet"
              body={`Benchmarks appear once ${data.min_businesses} similar businesses share each figure.`}
            />
          </Card>
        )
      ) : null}
    </div>
  );
}

interface ExperimentRow {
  id: string;
  name: string;
  hypothesis: string;
  status: string;
  winner: string | null;
  min_samples: number;
  result: { prob_best?: Record<string, number>; rates?: Record<string, number | null>; leader?: string | null };
  variants: { key: string; label: string; reach: number; engagements: number }[];
  started_at: string;
}

function Experiments({ bid }: { bid: string }) {
  const { data, isLoading } = useApi<{ items: ExperimentRow[]; min_reach: number; confidence: number }>(
    gpath(bid, "/experiments"),
  );
  if (isLoading || !data) return <Loading />;
  if (!data.items.length) {
    return (
      <Card>
        <EmptyState
          title="No tests yet"
          body="Open a post that's waiting for review and choose A/B test on any platform. Version B posts at the same hour two days later, and the winner shapes what's planned next."
        />
      </Card>
    );
  }
  return (
    <div className="space-y-4">
      {data.items.map((e) => (
        <Card key={e.id} className="p-5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold">{e.name}</div>
              {e.hypothesis ? <div className="text-[13px] text-muted-foreground">{e.hypothesis}</div> : null}
            </div>
            <Badge tone={e.winner ? "good" : e.status === "running" ? "accent" : "neutral"}>
              {e.winner ? `Version ${e.winner} won` : e.status === "running" ? "Collecting results" : "No clear winner"}
            </Badge>
          </div>
          <ul className="mt-4 space-y-3">
            {e.variants.map((v) => {
              const rate = e.result.rates?.[v.key];
              const chance = e.result.prob_best?.[v.key];
              return (
                <li key={v.key} className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_160px] sm:items-center">
                  <div className="min-w-0 text-[13px]">
                    <span className={cn("mr-2 font-semibold", e.winner === v.key && "text-success")}>{v.key}</span>
                    <span className="text-foreground/80">{v.label}</span>
                  </div>
                  <div className="text-right text-xs tabular">
                    <div className="font-medium">{rate != null ? formatPercent(rate, 1) : "—"} engagement</div>
                    <div className="text-muted-foreground">
                      {formatCompact(v.reach)} reached{chance != null ? ` · ${formatPercent(chance, 0)} best` : ""}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="mt-3 text-xs text-muted-foreground">
            Indicative: versions post on different days. A winner needs {data.min_reach.toLocaleString()} people reached
            on each and a {formatPercent(data.confidence, 0)} chance of being better.
          </p>
        </Card>
      ))}
    </div>
  );
}

export function Analytics() {
  const bid = useBid();
  const currency = useCurrency(bid);
  const [days, setDays] = useState("30");
  const search = useSearch({ strict: false }) as { tab?: string };
  const navigate = useNavigate();
  const tab = search.tab ?? "overview";
  const setTab = (v: string) => navigate({ to: ".", search: { tab: v } as never, replace: true });
  const { data, isLoading, error, refetch } = useApi<Overview>(gpath(bid, `/analytics/overview?days=${days}`));
  const attribution = useApi<Attribution>(gpath(bid, "/analytics/attribution?days=90"));
  const d = data;
  return (
    <div>
      <PageHeader
        title="Analytics"
        subtitle="What's growing, where it comes from, and what to do more of."
        actions={
          <Segmented
            value={days}
            onChange={setDays}
            options={[
              { value: "7", label: "7 days" },
              { value: "30", label: "30 days" },
              { value: "90", label: "90 days" },
            ]}
          />
        }
      />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="working">What's working</TabsTrigger>
          <TabsTrigger value="reports">Weekly reviews</TabsTrigger>
          <TabsTrigger value="experiments">A/B tests</TabsTrigger>
          <TabsTrigger value="benchmarks">Benchmarks</TabsTrigger>
        </TabsList>
        <TabsContent value="overview">
          {isLoading ? (
            <Loading rows={4} />
          ) : error ? (
            <LoadError error={error} retry={refetch} />
          ) : (
            <div className="space-y-4">
              <Trends data={d!} currency={currency} days={days} />
              <Card>
                <CardHeader
                  title="Channels"
                  subtitle="Leads and customers are credited to the channel of their first touch."
                />
                <ChannelTable rows={d!.channels} />
              </Card>
              <Card>
                <CardHeader
                  title="Campaigns"
                  subtitle="Last 90 days: the leads each campaign found first, and those it was the last to talk to before they came in."
                />
                <DataTable
                  label="Campaigns and the leads they brought"
                  rows={attribution.data?.campaigns ?? []}
                  rowKey={(c) => c.campaign_id}
                  columns={[
                    { header: "Campaign", cell: (c) => <span className="font-medium">{c.name}</span> },
                    { header: "Found them", align: "right", cell: (c) => formatNumber(c.first_touch_leads) },
                    { header: "Won them over", align: "right", cell: (c) => formatNumber(c.last_touch_leads) },
                    { header: "Revenue", align: "right", cell: (c) => formatMoney(c.revenue_minor, currency) },
                  ]}
                  empty={<p className="px-5 pb-5 text-sm text-muted-foreground">No attributed results yet.</p>}
                />
              </Card>
              <p className="px-1 text-[13px] text-muted-foreground">
                {formatNumber(d!.links.clicks)} clicks on your short links and {formatNumber(d!.referrals)} referrals.
                AI work in these {days} days cost {formatMoney(Math.round(d!.compute.micro_usd / 10_000), "USD")} (
                {formatNumber(d!.compute.calls)} calls).
              </p>
            </div>
          )}
        </TabsContent>
        <TabsContent value="working">
          <Working bid={bid} days={Number(days)} />
        </TabsContent>
        <TabsContent value="experiments">
          <Experiments bid={bid} />
        </TabsContent>
        <TabsContent value="benchmarks">
          <Benchmarks bid={bid} />
        </TabsContent>
        <TabsContent value="reports">
          <Reports bid={bid} />
        </TabsContent>
      </Tabs>
    </div>
  );
}

interface ReportDetail {
  id: string;
  kind: string;
  period_start: string;
  period_end: string;
  narrative: string;
  data: Record<string, unknown> & {
    channels?: Overview["channels"];
    leads?: number;
    leads_prev?: number;
    customers?: number;
    customers_prev?: number;
    subscribers?: number;
    subscribers_prev?: number;
    revenue_minor?: number;
    revenue_prev_minor?: number;
  };
}

export function Report() {
  const bid = useBid();
  const currency = useCurrency(bid);
  const { id } = useParams({ strict: false }) as { id: string };
  const { data, isLoading, error } = useApi<ReportDetail>(gpath(bid, `/analytics/reports/${id}`));
  if (isLoading) return <Loading rows={3} />;
  if (error) return <LoadError error={error} />;
  const r = data!;
  const d = r.data;
  const change = (now?: number, prev?: number) =>
    prev ? { value: formatPercent(Math.abs((now ?? 0) - prev) / prev, 0), good: (now ?? 0) >= prev } : null;
  return (
    <div className="mx-auto max-w-3xl">
      <Link to={`/b/${bid}/analytics` as string} className="mb-4 inline-flex items-center gap-1 text-sm text-link">
        <ArrowLeft className="size-4" />
        Analytics
      </Link>
      <p className="text-[13px] text-muted-foreground">
        {sentence(r.kind)} review · {formatDate(r.period_start, { day: "numeric", month: "long" })} –{" "}
        {formatDate(r.period_end, { day: "numeric", month: "long" })}
      </p>
      <h1 className="mt-1 mb-6 text-2xl leading-8 font-semibold tracking-[-0.02em]">This week</h1>
      <div className="mb-8 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatTile label="Leads" value={formatNumber(d.leads)} delta={change(d.leads, d.leads_prev)} />
        <StatTile
          label="Subscribers"
          value={formatNumber(d.subscribers)}
          delta={change(d.subscribers, d.subscribers_prev)}
        />
        <StatTile label="Customers" value={formatNumber(d.customers)} delta={change(d.customers, d.customers_prev)} />
        <StatTile
          label="Revenue"
          value={formatMoney(d.revenue_minor ?? 0, currency, { compact: true })}
          delta={change(d.revenue_minor, d.revenue_prev_minor)}
        />
      </div>
      <article className="space-y-4 text-[15px] leading-[1.7] text-foreground/80">
        {r.narrative.split(/\n{2,}/).map((para) => (
          <p key={para.slice(0, 40)}>{para}</p>
        ))}
      </article>
      {d.channels?.length ? (
        <Card className="mt-8">
          <CardHeader title="By channel" />
          <ChannelTable rows={d.channels} />
        </Card>
      ) : null}
    </div>
  );
}
