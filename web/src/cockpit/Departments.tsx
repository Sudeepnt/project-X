/**
 * What everyone is doing: one row per department with the one thing it is on now, what is wrong there if anything is,
 * and how many cards wait. The Project X people have a row of their own. It follows by itself, like the Live page; a row
 * opens that department's board.
 */
import { ChevronRight, Headset } from "lucide-react";
import { type Floor, type FloorRoom, floorPath, useFloorLive } from "@/components/floor/data";
import { AgentMark, DepartmentMark } from "@/components/floor/marks";
import { Fresh, lineOf, Tally } from "@/components/floor/parts";
import { Button, Card, CardHeader, Skeleton } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatNumber } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useApi } from "@/lib/queries";
import type { Department } from "./types";

const row =
  "group flex min-h-14 items-center gap-3 px-5 py-2.5 transition-colors hover:bg-muted/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring";

export function Departments({ bid }: { bid: string }) {
  const floor = useFloorLive<Floor>(bid, floorPath(bid));
  const reports = useApi<{ items: Department[] }>(bpath(bid, "/executives"));
  /** What is wrong in a department; that cards wait is said by the count beside it. */
  const wrong = (key: string) => {
    const d = reports.data?.items.find((r) => r.module === key);
    if (!d || d.status === "on_track") return null;
    const why = d.why?.find((w) => !/^A decision has waited/.test(w));
    return why ? { text: why, stuck: d.status === "blocked" } : null;
  };
  const f = floor.data;
  return (
    <Card className="overflow-hidden">
      <CardHeader
        title="What everyone is doing"
        subtitle={
          f
            ? `${formatNumber(f.counts.agents)} agents${
                f.counts.our_people
                  ? ` and ${f.counts.our_people === 1 ? "1 person" : `${formatNumber(f.counts.our_people)} people`} at Project X`
                  : ""
              }. ${f.counts.done_today ? `${formatNumber(f.counts.done_today)} things done today.` : "Nothing finished yet today."}`
            : "Every department, and what it is on right now."
        }
        action={
          <Link to={`/b/${bid}/live` as string} tabIndex={-1}>
            <Button size="sm" variant="ghost">
              Watch live
            </Button>
          </Link>
        }
      />
      {floor.error && !f ? (
        <p className="px-5 pb-5 text-sm text-muted-foreground">
          This could not be loaded.{" "}
          <button type="button" className="font-medium text-link underline" onClick={() => floor.refetch()}>
            Try again
          </button>
        </p>
      ) : !f ? (
        <div className="space-y-2 px-5 pb-5">
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
        </div>
      ) : (
        <ul className="divide-y divide-border border-t border-border">
          {f.departments.map((d) => (
            <li key={d.key}>
              <Row bid={bid} d={d} wrong={wrong(d.key)} />
            </li>
          ))}
          <li>
            <OurRow bid={bid} f={f} />
          </li>
        </ul>
      )}
    </Card>
  );
}

const Open = () => (
  <ChevronRight
    aria-hidden
    className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 rtl:rotate-180"
  />
);

function Row({ bid, d, wrong }: { bid: string; d: FloorRoom; wrong: { text: string; stuck: boolean } | null }) {
  const now = d.now;
  return (
    <Link to={`/b/${bid}/live/${d.key}` as string} className={row}>
      <DepartmentMark department={d.key} size={34} />
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-x-3">
          <span className="text-sm leading-5 font-semibold">{d.name}</span>
          <Tally state="working" n={d.working} beat={now?.now}>
            working
          </Tally>
          <Tally state="with_us" n={d.with_us}>
            with Project X
          </Tally>
          <Tally state="needs_you" n={d.needs_you}>
            {d.needs_you === 1 ? "needs you" : "need you"}
          </Tally>
        </span>
        {now && now.state !== "needs_you" ? (
          <span className="mt-0.5 flex min-w-0 items-center gap-1.5 text-[13px] leading-[18px] text-muted-foreground">
            <AgentMark agent={now.key} state={now.state} size={18} />
            <span className="min-w-0 truncate">
              {now.title}: <Fresh words={lineOf(now)} />
            </span>
          </span>
        ) : null}
        {wrong ? (
          <span
            className={cn("mt-0.5 block text-[13px] leading-[18px]", wrong.stuck ? "text-destructive" : "text-warning")}
          >
            {wrong.text}
          </span>
        ) : null}
      </span>
      <Open />
    </Link>
  );
}

function OurRow({ bid, f }: { bid: string; f: Floor }) {
  const { people, in_hand, waiting, done_today } = f.projectx;
  const busy = people.find((p) => p.doing.length);
  const here = people.filter((p) => p.here).length;
  return (
    <Link to={`/b/${bid}/live/projectx` as string} className={row}>
      <span
        aria-hidden
        className="flex size-[34px] shrink-0 items-center justify-center rounded-[10px] bg-primary text-primary-foreground"
      >
        <Headset className="size-[17px]" strokeWidth={1.8} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-x-3">
          <span className="text-sm leading-5 font-semibold">Project X people</span>
          <Tally state="with_us" n={in_hand}>
            in hand
          </Tally>
          {waiting ? (
            <span className="text-[13px] text-muted-foreground tabular">{formatNumber(waiting)} in line</span>
          ) : null}
        </span>
        <span className="mt-0.5 block truncate text-[13px] leading-[18px] text-muted-foreground">
          <Fresh
            words={
              busy
                ? `${busy.name}: ${busy.doing[0]?.title}`
                : done_today
                  ? `${formatNumber(done_today)} done for you today`
                  : here
                    ? `${here === 1 ? "1 person is" : `${here} people are`} here now, nothing sent to them`
                    : "Real people who take work off you"
            }
          />
        </span>
      </span>
      <Open />
    </Link>
  );
}
