/** One business at a glance: what waits and for whom, the days it has to keep, who is on it, and its help wallet. */
import { ArrowLeft, Building2, CalendarCheck, MapPinned, Telescope, Waypoints } from "lucide-react";
import { useState } from "react";
import { DataTable, Facts, Loaded, Section, Stat, Stats, useParam } from "@/components/kit";
import { MapEditor } from "@/components/map/editor";
import { Badge, Button, Card, EmptyState, PageHeader } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatDate, formatDateTime, formatDay, formatNumber, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import { useApi } from "@/lib/queries";
import { PeopleSheet } from "./people";
import type { Client, Person } from "./types";
import { WalletCard } from "./wallet";
import { CLIENTS, countryName, dueWord, kindWord, waited, whoWord } from "./words";

const quiet =
  "inline-flex h-9 items-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium whitespace-nowrap hover:bg-muted";

export function ClientPage({ id, onBack }: { id: string; onBack: () => void }) {
  const query = useApi<Client>(`${CLIENTS}/${encodeURIComponent(id)}`, { refetchInterval: 60_000 });
  const [view, setView] = useParam("view");
  const back = (
    <Button variant="ghost" size="sm" className="mb-3" icon={<ArrowLeft className="size-4" />} onClick={onBack}>
      All businesses
    </Button>
  );
  if (query.error instanceof ApiError && [404, 422].includes(query.error.status)) {
    return (
      <div>
        {back}
        <Card>
          <EmptyState
            icon={<Building2 className="size-6" />}
            title="You don't look after this business"
            body="It may have been given to someone else, or it has closed. Ask our staff if you think it should be yours."
          />
        </Card>
      </div>
    );
  }
  if (view === "map" && query.data) {
    return (
      <div>
        <Button
          variant="ghost"
          size="sm"
          className="mb-3"
          icon={<ArrowLeft className="size-4" />}
          onClick={() => setView(null)}
        >
          {query.data.name}
        </Button>
        <PageHeader
          title={`The map of ${query.data.name}`}
          subtitle="What this business works with that nobody else does. You see how many records there are, never what is in them. They are told of every change you publish."
        />
        <MapEditor base={`/api/v1/bench/map/${encodeURIComponent(id)}/edit`} side="projectx" />
      </div>
    );
  }
  return (
    <div>
      {back}
      <Loaded query={query}>{(c) => <Glance c={c} onMap={() => setView("map")} />}</Loaded>
    </div>
  );
}

function name(p: Person | null): string {
  if (!p) return "Nobody yet";
  return p.away ? `${p.name} (away at the moment)` : p.name;
}

function Glance({ c, onMap }: { c: Client; onMap: () => void }) {
  const [people, setPeople] = useState(false);
  const count = (who: (w: string) => boolean) => c.waiting.filter((w) => who(w.for)).reduce((n, w) => n + w.count, 0);
  const ours = count((w) => w === "projectx");
  const theirs = count((w) => w !== "projectx");
  const done = c.done_lately.reduce((n, d) => n + d.count, 0);
  const late = c.dates.filter((d) => d.late).length;
  return (
    <div>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            {c.name}
            {c.practice ? <Badge>Practice</Badge> : null}
          </span>
        }
        subtitle={`${c.plan_name} plan, ${countryName(c.country)}. With us since ${formatDate(c.since, { day: "numeric", month: "short", year: "numeric" })}.`}
        actions={
          <>
            <button type="button" onClick={onMap} className={quiet}>
              <Waypoints className="size-4" aria-hidden /> Their map
            </button>
            <Link to={"/desk" as string} search={{ tab: "work", house: c.business_id } as never} className={quiet}>
              <MapPinned className="size-4" aria-hidden /> Open their work
            </Link>
            <Link to={"/desk/ask" as string} search={{ business: c.business_id } as never} className={quiet}>
              <Telescope className="size-4" aria-hidden /> Ask a what-if
            </Link>
          </>
        }
      />
      <Stats>
        <Stat label="Waiting for us" value={formatNumber(ours)} tone={ours ? "warning" : undefined} />
        <Stat label="Waiting for them" value={formatNumber(theirs)} hint="The owner or their team" />
        <Stat label="Finished" value={formatNumber(done)} hint={`In the last ${c.done_days} days`} />
        <Stat
          label="Last activity"
          value={c.last_activity_at ? timeAgo(c.last_activity_at) : "None yet"}
          hint={c.last_activity_at ? formatDateTime(c.last_activity_at) : undefined}
        />
      </Stats>

      <Section
        title="What waits"
        subtitle="By kind only. You read the work itself once you take it from the round."
        flush
      >
        <DataTable
          label="What waits"
          rows={c.waiting}
          rowKey={(w) => `${w.for}-${w.kind}-${w.work}`}
          empty={<EmptyState title="Nothing waits" body="Nobody here needs a person right now." />}
          columns={[
            {
              header: "What",
              cell: (w) => (
                <span className="block">
                  <span className="block font-medium">{kindWord(w.kind)}</span>
                  {w.work ? (
                    <span className="block text-[13px] font-normal text-muted-foreground">{w.work}</span>
                  ) : null}
                </span>
              ),
            },
            { header: "For", className: "whitespace-nowrap", cell: (w) => whoWord(w.for) },
            { header: "How many", align: "right", cell: (w) => formatNumber(w.count) },
            {
              header: "Longest wait",
              align: "right",
              className: "whitespace-nowrap",
              cell: (w) => waited(w.oldest_minutes),
            },
          ]}
        />
      </Section>

      <Section
        title="Days to keep"
        subtitle={
          late
            ? "Promises to customers and filings, the soonest first. Some are already late."
            : "Promises to customers and filings, the soonest first."
        }
        flush
      >
        <DataTable
          label="Days to keep"
          rows={c.dates.map((d, i) => ({ ...d, key: `${d.kind}-${d.day}-${i}` }))}
          rowKey={(d) => d.key}
          empty={
            <EmptyState
              icon={<CalendarCheck className="size-6" />}
              title="No dates coming up"
              body="A customer waiting for an answer, a job with a day, or a filing that is due shows up here."
            />
          }
          columns={[
            { header: "What", cell: (d) => dueWord(d.kind) },
            {
              header: "When",
              className: "whitespace-nowrap",
              cell: (d) => (d.at ? formatDateTime(d.at) : formatDay(d.day)),
            },
            {
              header: "",
              align: "right",
              cell: (d) => (d.late ? <Badge tone="critical">Late</Badge> : <Badge>Coming up</Badge>),
            },
          ]}
        />
        {c.dates_total > c.dates.length ? (
          <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
            These are the soonest {c.dates.length} of {formatNumber(c.dates_total)}.
          </p>
        ) : null}
      </Section>

      <div className="grid items-start gap-5 lg:grid-cols-2">
        <div>
          <Section
            title="Who is on it"
            action={
              c.staff ? (
                <Button size="sm" onClick={() => setPeople(true)}>
                  Change
                </Button>
              ) : null
            }
          >
            <Facts
              rows={[
                ["Looks after it", !c.staff && c.my_role === "primary" ? "You" : name(c.primary)],
                ["Steps in when they're away", !c.staff && c.my_role === "backup" ? "You" : name(c.backup)],
              ]}
            />
          </Section>
          <Section title="Finished lately" subtitle={`The last ${c.done_days} days, by who did it.`}>
            {c.done_lately.length ? (
              <ul className="divide-y divide-border text-sm">
                {c.done_lately.map((d) => (
                  <li key={`${d.by}-${d.kind}-${d.work}`} className="flex items-baseline justify-between gap-4 py-2">
                    <span className="min-w-0">
                      <span className="block">{d.work ?? kindWord(d.kind)}</span>
                      <span className="block text-[13px] text-muted-foreground">{whoWord(d.by)}</span>
                    </span>
                    <span className="tabular">{formatNumber(d.count)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">Nothing that needed a person was finished.</p>
            )}
          </Section>
        </div>
        <WalletCard c={c} />
      </div>
      {c.staff ? <PeopleSheet c={c} open={people} onClose={() => setPeople(false)} /> : null}
    </div>
  );
}
