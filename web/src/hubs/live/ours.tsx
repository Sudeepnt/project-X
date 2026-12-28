/** What the Project X people do for this business: who they are, what they hold, what they did and how long it took. */
import { Repeat2 } from "lucide-react";
import { useMemo } from "react";
import { Board, type BoardColumn, type Opens } from "@/components/floor/board";
import type { OurPerson, OurRoom } from "@/components/floor/data";
import { DepartmentMark, PersonMark, StateDot } from "@/components/floor/marks";
import { Fresh, PART, Tally, whereabouts } from "@/components/floor/parts";
import { RoomHead, SideBlock } from "@/components/floor/room";
import { Button } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { formatDuration, formatNumber, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";

export function OurBoard({ bid, room, onCard }: { bid: string; room: OurRoom; onCard: (id: string) => void }) {
  const columns = useMemo<BoardColumn[]>(
    () => [
      { id: "next", title: "In line", empty: "Nothing in line", cards: room.columns.next, total: room.totals.next },
      {
        id: "working",
        title: "On it now",
        empty: "Nobody is on anything of yours right now",
        cards: room.columns.working,
        total: room.totals.working,
      },
      {
        id: "needs_you",
        title: "Back with you",
        empty: "Nothing was handed back",
        tone: "amber",
        cards: room.columns.needs_you,
        total: room.totals.needs_you,
      },
      {
        id: "done",
        title: "Done today",
        empty: "Nothing yet today",
        cards: room.columns.done,
        total: room.totals.done,
      },
    ],
    [room],
  );
  const opens: Opens = (c) => (c.decision_id ? { onClick: () => onCard(c.decision_id as string) } : null);
  const here = room.people.filter((p) => p.here).length;
  return (
    <div>
      <RoomHead
        mark={<DepartmentMark department="projectx" size={44} />}
        name={room.name}
        note={here ? `${here === 1 ? "1 is" : `${here} are`} at their desk now` : "Real people who take work off you"}
        back={{ to: areaPath(bid, "live"), label: "Everyone" }}
        tallies={
          <>
            <Tally state="with_us" n={room.totals.working}>
              in hand
            </Tally>
            <Tally state="needs_you" n={room.totals.needs_you}>
              back with you
            </Tally>
          </>
        }
        actions={
          <Link to={`/b/${bid}/help` as string} tabIndex={-1}>
            <Button>Ask them for something</Button>
          </Link>
        }
      />
      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {room.people.map((p) => (
          <Person key={p.id} p={p} />
        ))}
        <div className="flex flex-col justify-between gap-3 rounded-xl bg-muted/70 p-4 ring-1 ring-border">
          <SideBlock title="This week">
            <p className="text-[22px] leading-7 font-semibold tracking-[-0.02em] tabular">
              {formatNumber(room.week.done)} done for you
            </p>
            {room.week.minutes >= 1 ? (
              <p className="text-[13px] text-muted-foreground">{formatDuration(room.week.minutes)} of their time</p>
            ) : null}
          </SideBlock>
          <p className="flex items-start gap-2 text-[13px] leading-[18px] text-muted-foreground">
            <Repeat2 aria-hidden className="mt-0.5 size-3.5 shrink-0" />
            <span>
              {room.always.length
                ? `Always goes to them: ${room.always.join(", ")}. `
                : "Nothing goes to them by itself. "}
              <Link to={`/b/${bid}/decisions` as string} className="font-medium text-link hover:underline">
                Choose what does
              </Link>
            </span>
          </p>
        </div>
      </div>
      <Board columns={columns} asOf={columns} opens={opens} />
    </div>
  );
}

function Person({ p }: { p: OurPerson }) {
  const job = p.doing[0];
  return (
    <div className="rounded-xl bg-card p-4 ring-1 ring-border">
      <div className="flex items-center gap-3">
        <PersonMark name={p.name} here={p.here} size={40} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-semibold">{p.name}</span>
          <span className="block truncate text-[13px] text-muted-foreground">{PART[p.part]}</span>
        </span>
        <span className="shrink-0 text-xs text-muted-foreground">{whereabouts(p)}</span>
      </div>
      <p className="mt-3 flex min-h-9 items-start gap-2 text-[13px] leading-[18px]">
        <StateDot state={job ? "with_us" : "quiet"} beat={!!job && p.here} className="mt-[5px]" />
        <span className="line-clamp-2 min-w-0 [overflow-wrap:anywhere]">
          <Fresh
            words={
              job
                ? `On it: ${job.title}`
                : p.latest?.done_at
                  ? `Last did: ${p.latest.title}, ${timeAgo(p.latest.done_at)}`
                  : "Nothing of yours in hand"
            }
          />
        </span>
      </p>
      <p className="mt-2 text-[13px] text-muted-foreground tabular">
        {formatNumber(p.done_today)} today · {formatNumber(p.done_week)} this week
      </p>
    </div>
  );
}
