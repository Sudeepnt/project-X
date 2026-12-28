/**
 * Live, for our own people: who of us is at their desk, on what and for whom, and what every client's agents are doing.
 * A client opens into the same chart and boards they see themselves, without their customers' names or words.
 */
import { ArrowLeft, ArrowUpRight, Search } from "lucide-react";
import { useDeferredValue, useState } from "react";
import type { Opens } from "@/components/floor/board";
import { OrgChart } from "@/components/floor/chart";
import type { Day, Floor, Room } from "@/components/floor/data";
import { DayLine } from "@/components/floor/day";
import { AgentMark, DepartmentMark, PersonMark, StateDot } from "@/components/floor/marks";
import { Fresh, Tally, whereabouts } from "@/components/floor/parts";
import { RoomView } from "@/components/floor/room";
import { Loaded, Stat, Stats, useParam } from "@/components/kit";
import { Badge, Card, CardHeader, EmptyState, Input, PageHeader, Segmented } from "@/components/ui";
import { Tile } from "@/components/ui/marks";
import { cn } from "@/lib/cn";
import { formatNumber, formatWait, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import { useApi } from "@/lib/queries";

const FLOOR = "/api/v1/bench/floor";
const BEAT = 6_000;

interface Hand {
  key: string;
  title: string;
  agent: string;
  business: string;
  since: string;
  due: string | null;
  late: boolean;
}
interface Colleague {
  id: string;
  name: string;
  me: boolean;
  away: boolean;
  here: boolean;
  last_here: string | null;
  clients: number;
  room_for: number;
  waiting: number;
  oldest: string | null;
  in_hand: number;
  doing: Hand[];
  done_today: number;
  done_week: number;
  minutes_each: number | null;
}
interface ClientLine {
  business_id: string;
  name: string;
  practice: boolean;
  my_role: string | null;
  person: string | null;
  waiting: number;
  in_hand: number;
  running: number;
  done_day: number;
  agent: string | null;
  agent_title: string | null;
  line: string | null;
  at: string | null;
}
interface DeskFloor {
  at: string;
  staff: boolean;
  people: Colleague[];
  clients: ClientLine[];
  total: number;
  counts: { here: number; in_hand: number; waiting: number; done_today: number; running: number };
}

const minutesSince = (iso: string) => (Date.now() - new Date(iso).getTime()) / 60_000;
const clientPath = (id: string, room?: string) => `/desk/floor?business=${id}${room ? `&room=${room}` : ""}`;

export function Page() {
  const [business] = useParam("business");
  const [room] = useParam("room");
  if (business && room) return <ClientRoom key={`${business}/${room}`} id={business} module={room} />;
  if (business) return <Client key={business} id={business} />;
  return <Everyone />;
}

function Everyone() {
  const [typed, setTyped] = useState("");
  const search = useDeferredValue(typed.trim());
  const floor = useApi<DeskFloor>(`${FLOOR}${search ? `?search=${encodeURIComponent(search)}` : ""}`, {
    refetchInterval: BEAT,
    keep: true,
  });
  return (
    <div>
      <PageHeader title="Live" subtitle="Who of us is on what right now, and what is going on at every client." />
      <Loaded query={floor} rows={5}>
        {(f) => (
          <>
            <Stats>
              <Stat label="At their desk" value={formatNumber(f.counts.here)} hint={`of ${f.people.length} of us`} />
              <Stat label="In hand" value={formatNumber(f.counts.in_hand)} hint="Being done right now" />
              <Stat label="Waiting for one of us" value={formatNumber(f.counts.waiting)} hint={oldest(f.people)} />
              <Stat label="Done today" value={formatNumber(f.counts.done_today)} hint="By a person, for a client" />
            </Stats>
            <h2 className="mb-3 text-sm font-semibold">Our people</h2>
            {f.people.length ? (
              <ul className="mb-6 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {f.people.map((p) => (
                  <li key={p.id}>
                    <PersonCard p={p} />
                  </li>
                ))}
              </ul>
            ) : (
              <Card className="mb-6">
                <EmptyState
                  title="Nobody is on the desk yet"
                  body="People show here once staff add them to the team."
                />
              </Card>
            )}
            <OurDay />
            <Card className="overflow-hidden">
              <CardHeader
                title={f.staff ? "Every client" : "Your clients"}
                subtitle="What waits for us, and what the agents did last. Open one to see its departments."
                className="flex-wrap"
                action={
                  <span className="relative block w-full sm:w-60">
                    <Search
                      aria-hidden
                      className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
                    />
                    <Input
                      value={typed}
                      onChange={(e) => setTyped(e.target.value)}
                      placeholder="Find a client"
                      aria-label="Find a client"
                      className="ps-9"
                    />
                  </span>
                }
              />
              {f.clients.length ? (
                <ul className="divide-y divide-border border-t border-border">
                  {f.clients.map((c) => (
                    <li key={c.business_id}>
                      <ClientRow c={c} />
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState
                  title={search ? "No client by that name" : "No clients yet"}
                  body={search ? "Try part of the name." : "Once you look after a business, it shows here."}
                />
              )}
              {f.total > f.clients.length ? (
                <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
                  The first {formatNumber(f.clients.length)} of {formatNumber(f.total)}. Search to find another.
                </p>
              ) : null}
            </Card>
          </>
        )}
      </Loaded>
    </div>
  );
}

const HERE = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

/** The day of each of us by the hour: what was done and for whom, what is in hand, and what is wanted by when. */
function OurDay() {
  const day = useApi<Day>(`${FLOOR}/day?tz=${encodeURIComponent(HERE)}`, { refetchInterval: 15_000 });
  if (!day.data?.lanes.length) return null;
  return (
    <div className="mb-6">
      <DayLine day={day.data} title="Our day" to={() => null} opens={() => null} />
    </div>
  );
}

/** A client's day, or one department's, without their customers' names. */
function TheirDay({ id, module }: { id: string; module?: string }) {
  const day = useApi<Day>(`${FLOOR}/${id}/day${module ? `?module=${module}` : ""}`, { refetchInterval: 15_000 });
  return (
    <Loaded query={day} rows={5}>
      {(d) => (
        <DayLine
          day={d}
          title="Their day"
          to={(lane) => (lane.kind === "department" ? `${clientPath(id, lane.key)}&view=day` : null)}
          opens={() => null}
        />
      )}
    </Loaded>
  );
}

function useView(first: string) {
  const [view, setView] = useParam("view");
  const today = view === "day";
  const choose = (
    <Segmented
      value={today ? "day" : "now"}
      onChange={(v) => setView(v === "day" ? "day" : null)}
      options={[
        { value: "now", label: first },
        { value: "day", label: "Today" },
      ]}
    />
  );
  return [today, choose] as const;
}

function oldest(people: Colleague[]): string {
  const first = people
    .map((p) => p.oldest)
    .filter((o): o is string => !!o)
    .sort()[0];
  return first ? `The longest for ${formatWait(minutesSince(first))}` : "Nobody waits";
}

/** One of us: at their desk or not, what they hold and for whom, and how full their day is. */
function PersonCard({ p }: { p: Colleague }) {
  return (
    <div className="flex h-full flex-col rounded-xl bg-card p-4 ring-1 ring-border">
      <div className="flex items-center gap-3">
        <PersonMark name={p.name} here={p.here} size={40} />
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2">
            <span className="truncate text-sm font-semibold">{p.name}</span>
            {p.me ? <Badge>You</Badge> : null}
          </span>
          <span className="block truncate text-[13px] text-muted-foreground">
            {p.clients === 1 ? "1 client" : `${formatNumber(p.clients)} clients`}
            {p.waiting ? `, ${formatNumber(p.waiting)} waiting` : ""}
          </span>
        </span>
        <span className="shrink-0 text-xs text-muted-foreground">{whereabouts(p)}</span>
      </div>
      {p.doing.length ? (
        <ul className="mt-3 space-y-2">
          {p.doing.slice(0, 3).map((j) => (
            <li key={j.key} className="flex animate-in items-start gap-2.5 rounded-lg bg-muted/70 px-2.5 py-2">
              <AgentMark agent={j.agent} size={26} />
              <span className="min-w-0 flex-1">
                <span className="line-clamp-2 text-[13px] leading-[17px] font-medium">{j.title}</span>
                <span className="block truncate text-xs leading-4 text-muted-foreground">
                  {j.business}, for {formatWait(minutesSince(j.since))}
                </span>
              </span>
              {j.late ? <Badge tone="critical">Late</Badge> : null}
            </li>
          ))}
          {p.in_hand > 3 ? (
            <li className="text-[13px] text-muted-foreground">And {formatNumber(p.in_hand - 3)} more in hand</li>
          ) : null}
        </ul>
      ) : (
        <p className="mt-3 flex items-center gap-2 text-[13px] text-muted-foreground">
          <StateDot state="quiet" /> Nothing in hand
        </p>
      )}
      <div className="mt-auto pt-3">
        <span aria-hidden className="block h-1 overflow-hidden rounded-full bg-accent">
          <span
            className={cn("block h-full rounded-full", p.clients > p.room_for ? "bg-warning-solid" : "bg-brand")}
            style={{ width: `${Math.min(100, p.room_for ? (p.clients / p.room_for) * 100 : 0)}%` }}
          />
        </span>
        <p className="mt-1.5 flex flex-wrap justify-between gap-x-3 text-[13px] text-muted-foreground tabular">
          <span className={cn(p.clients > p.room_for && "text-warning")}>
            {p.clients > p.room_for
              ? `${formatNumber(p.clients - p.room_for)} more clients than they have room for`
              : `Room for ${formatNumber(p.room_for - p.clients)} more`}
          </span>
          <span>
            {formatNumber(p.done_today)} done today, {formatNumber(p.done_week)} this week
          </span>
        </p>
      </div>
    </div>
  );
}

function ClientRow({ c }: { c: ClientLine }) {
  return (
    <Link
      to={clientPath(c.business_id) as string}
      className="grid min-h-14 items-center gap-x-4 gap-y-1.5 px-5 py-3 transition-colors hover:bg-muted/60 md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)_190px]"
    >
      <span className="flex min-w-0 items-center gap-3">
        <Tile name={c.name} size={32} />
        <span className="min-w-0">
          <span className="block truncate text-sm font-medium">{c.name}</span>
          <span className="block truncate text-[13px] text-muted-foreground">
            {c.person ? `${c.person} looks after them` : "Nobody looks after them yet"}
          </span>
        </span>
      </span>
      <span className="flex min-w-0 items-center gap-2.5">
        {c.agent ? (
          <>
            <AgentMark agent={c.agent} size={24} />
            <span className="min-w-0 flex-1 truncate text-[13px] text-muted-foreground">
              <Fresh words={`${c.line}${c.running || !c.at ? "" : `, ${timeAgo(c.at)}`}`} />
            </span>
          </>
        ) : (
          <span className="text-[13px] text-muted-foreground">Nothing ran in the last day</span>
        )}
      </span>
      <span className="flex items-center gap-3 md:justify-end">
        <Tally state="working" n={c.running} beat>
          working
        </Tally>
        <Tally state="with_us" n={c.in_hand}>
          in hand
        </Tally>
        {c.waiting ? <Badge tone="warning">{formatNumber(c.waiting)} waiting</Badge> : null}
      </span>
    </Link>
  );
}

function Client({ id }: { id: string }) {
  const floor = useApi<Floor>(`${FLOOR}/${id}`, { refetchInterval: BEAT });
  const [today, choose] = useView("Everyone");
  return (
    <div>
      <Back to="/desk/floor" label="Everyone" />
      <Loaded query={floor} rows={5}>
        {(f) => (
          <>
            <PageHeader
              title={f.business.name}
              subtitle="Their departments and agents as they see them, without their customers' names or words."
              actions={
                <>
                  {choose}
                  <Link
                    to={`/desk/clients?business=${id}` as string}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-sm font-medium text-link hover:bg-muted pointer-coarse:h-11"
                  >
                    About this client
                    <ArrowUpRight aria-hidden className="size-4" />
                  </Link>
                </>
              }
            />
            {today ? (
              <TheirDay id={id} />
            ) : (
              <OrgChart
                desk
                floor={f}
                room={(key) => clientPath(id, key)}
                top={
                  <div className="mx-auto flex w-fit max-w-full items-center gap-3 rounded-xl bg-card px-4 py-3 ring-1 ring-border">
                    <Tile name={f.business.name} size={36} />
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-semibold">{f.business.name}</span>
                      <span className="flex flex-wrap items-center gap-x-3">
                        <Tally state="working" n={f.counts.working}>
                          working
                        </Tally>
                        <Tally state="with_us" n={f.counts.with_us}>
                          with us
                        </Tally>
                        <Tally state="needs_you" n={f.counts.needs_you}>
                          wait for them
                        </Tally>
                      </span>
                    </span>
                    {f.assistant ? (
                      <Link
                        to={clientPath(id, f.assistant.key) as string}
                        className="ms-2 inline-flex min-h-8 items-center gap-2 rounded-lg px-2 text-[13px] font-medium text-link hover:bg-muted"
                      >
                        <DepartmentMark department="spine" size={24} />
                        Their assistant
                      </Link>
                    ) : null}
                  </div>
                }
              />
            )}
          </>
        )}
      </Loaded>
    </div>
  );
}

function ClientRoom({ id, module }: { id: string; module: string }) {
  const room = useApi<Room>(`${FLOOR}/${id}/${module}`, { refetchInterval: BEAT });
  const [today, choose] = useView("Board");
  const opens: Opens = (c) =>
    // What is with us opens where the work is done; the rest of a client's work is theirs.
    c.key.startsWith("help:") ? { to: `/desk?tab=work&house=${id}&work=${c.key.slice(5)}` } : null;
  return (
    <Loaded query={room} rows={5}>
      {(r) => (
        <RoomView
          desk
          room={r}
          back={{ to: `${clientPath(id)}${today ? "&view=day" : ""}`, label: "Their departments" }}
          opens={opens}
          actions={choose}
          today={today ? <TheirDay id={id} module={module} /> : null}
        />
      )}
    </Loaded>
  );
}

function Back({ to, label }: { to: string; label: string }) {
  return (
    <Link
      to={to as string}
      className="-ms-1.5 mb-2 inline-flex min-h-7 items-center gap-1.5 rounded-md px-1.5 text-[13px] font-medium text-muted-foreground hover:text-foreground pointer-coarse:min-h-10"
    >
      <ArrowLeft aria-hidden className="size-4 rtl:rotate-180" />
      {label}
    </Link>
  );
}
