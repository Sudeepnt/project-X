/**
 * Today by the hour: a line for the meetings, for every department (or every agent of one) and for each person, with
 * what is done behind the line that marks the time, and what is planned ahead of it. Pressing a block says what is in
 * it. Nothing is drawn that no record says: a line without blocks did nothing yet.
 */
import { CalendarDays, Check, ChevronRight, UserRoundX } from "lucide-react";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/panelo/ui/popover";
import { Card, EmptyState } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatNumber } from "@/lib/format";
import { Link } from "@/lib/nav";
import type { Day, DayBlock, DayItem, DayLane, DayState } from "./data";
import { AgentMark, DepartmentMark, PersonMark, StateDot, tileOf } from "./marks";
import { whereabouts } from "./parts";

const HOUR = 3_600_000;
const NARROWEST_HOUR = 58; // px: under this the names of the hours touch
const LABEL = 208;
const BOX = 32; // the least a block is wide, and as high as one is
const ROW = 42;
const INSIDE = 128; // from this wide, a block holds its own words
const LEAST_WORDS = 76;

export type DayOpens = (item: DayItem) => (() => void) | null;

export interface Placed {
  block: DayBlock;
  left: number;
  width: number;
  row: number;
  words: "inside" | "after" | "before" | "none";
  room: number;
}

const wordsWidth = (b: DayBlock) => Math.min(210, Math.max(b.title.length, b.note.length) * 6.4);

/** Where each block of one line goes. Blocks that would lie on each other, or on each other's words, get a row more. */
export function place(blocks: DayBlock[], from: number, until: number, width: number, now?: number): Placed[] {
  const x = (iso: string) => ((new Date(iso).getTime() - from) / (until - from)) * width;
  const rows: Placed[][] = [];
  const line = now === undefined ? null : ((now - from) / (until - from)) * width;
  const edge = (p: Placed) => p.left + p.width + (p.words === "after" ? p.room : 0);
  for (const block of [...blocks].sort((a, b) => a.start.localeCompare(b.start))) {
    const wide = Math.max(BOX, x(block.end) - x(block.start));
    let left = Math.max(0, Math.min(x(block.start), width - wide));
    // A block is wider than a short piece of work: what has happened never reaches past the present, and what is
    // planned never lies behind it.
    if (line !== null && block.state === "planned") left = Math.min(width - wide, Math.max(left, line + 4));
    else if (line !== null && block.state !== "now" && new Date(block.end).getTime() <= (now ?? 0))
      left = Math.max(0, Math.min(left, line - wide - 2));
    const inside = wide >= INSIDE;
    const wanted = inside ? 0 : wordsWidth(block) + 8;
    const fits = (row: Placed[], loose: boolean) => row.every((p) => (loose ? p.left + p.width : edge(p)) + 6 <= left);
    let row = rows.findIndex((r) => fits(r, false));
    if (row < 0 && rows.length < 3) row = rows.length;
    if (row < 0) row = rows.findIndex((r) => fits(r, true));
    if (row < 0) row = rows.length;
    rows[row] ??= [];
    rows[row]?.push({ block, left, width: wide, row, words: inside ? "inside" : "after", room: wanted });
  }
  // Now that every block has its place, see how much room is left for words beside it. The words of what is over
  // stay behind the line that marks the time, where they can.
  for (const row of rows) {
    row.forEach((p, i) => {
      if (p.words === "inside") return;
      const right = p.left + p.width;
      const after = (row[i + 1]?.left ?? width) - right - 8;
      const over = line !== null && right <= line && right + Math.min(p.room, after) > line;
      const before = row[i - 1];
      const behind = p.left - (before ? edge(before) : 0) - 8;
      if (!over && after >= Math.min(p.room, LEAST_WORDS)) p.room = Math.min(after, 210);
      else if (behind >= Math.min(p.room, LEAST_WORDS)) {
        p.words = "before";
        p.room = Math.min(behind, 210);
      } else if (after >= Math.min(p.room, LEAST_WORDS)) p.room = Math.min(after, 210);
      else {
        p.words = "none";
        p.room = 0;
      }
    });
  }
  return rows.flat();
}

/** The hours worth showing: a working day, and more where something happened or is planned outside it. */
export function hours(day: Pick<Day, "from" | "until" | "at" | "lanes">): [number, number] {
  const start = new Date(day.from).getTime();
  const end = new Date(day.until).getTime();
  const all = day.lanes.flatMap((l) => l.blocks);
  const first = Math.min(start + 8 * HOUR, new Date(day.at).getTime(), ...all.map((b) => new Date(b.start).getTime()));
  const last = Math.max(
    start + 19 * HOUR,
    new Date(day.at).getTime() + HOUR,
    ...all.map((b) => new Date(b.end).getTime() + HOUR / 2),
  );
  return [
    start + Math.floor((first - start) / HOUR) * HOUR,
    Math.min(end, start + Math.ceil((last - start) / HOUR) * HOUR),
  ];
}

const SAYS: Record<DayState, string> = {
  done: "Done",
  now: "Now",
  planned: "Planned",
  asked: "Asked for a yes",
  late: "Late",
};

/** The width of the box, followed. */
function useWidth() {
  const ref = useRef<HTMLElement>(null);
  const [width, setWidth] = useState(1000);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const look = () => setWidth(el.clientWidth);
    look();
    const seen = new ResizeObserver(look);
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  return [ref, width] as const;
}

/** The time, moving on by itself between two answers of the server. */
function useNow(at: string) {
  const [now, setNow] = useState(() => new Date(at).getTime());
  useEffect(() => {
    const read = new Date(at).getTime();
    const since = Date.now();
    setNow(read);
    const t = setInterval(() => setNow(read + Date.now() - since), 20_000);
    return () => clearInterval(t);
  }, [at]);
  return now;
}

export function DayLine({
  day,
  title = "Today",
  to,
  opens,
  empty,
}: {
  day: Day;
  title?: string;
  /** Where a line opens: a department, our people. */
  to: (lane: DayLane) => string | null;
  /** What a piece of work in a block opens. */
  opens: DayOpens;
  empty?: ReactNode;
}) {
  const [ref, width] = useWidth();
  const now = useNow(day.at);
  const [from, until] = useMemo(() => hours(day), [day]);
  const narrow = width < 620;
  const label = narrow ? 0 : LABEL;
  const n = (until - from) / HOUR;
  const canvas = Math.max(n * NARROWEST_HOUR, width - label - 12);
  const marks = Array.from({ length: n + 1 }, (_, i) => from + i * HOUR);
  const at = Math.min(1, Math.max(0, (now - from) / (until - from))) * canvas;
  const clock = useMemo(
    () => ({
      hour: new Intl.DateTimeFormat(undefined, { hour: "numeric", timeZone: day.timezone }),
      minute: new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZone: day.timezone }),
    }),
    [day.timezone],
  );
  // Opens with the present in view, and what is ahead of it.
  const opened = useRef(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || opened.current || width === 1000) return;
    opened.current = true;
    el.scrollLeft = label + at - (width - label) * (narrow ? 0.76 : 0.62) - label;
  }, [ref, width, label, at, narrow]);
  const states = new Set(day.lanes.flatMap((l) => l.blocks.map((b) => b.state)));
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-5 py-3.5">
        <h2 className="me-auto text-[15px] font-semibold tracking-[-0.01em]">{title}</h2>
        {(["done", "now", "asked", "late", "planned"] as const)
          .filter((s) => states.has(s))
          .map((s) => (
            <span key={s} className="inline-flex items-center gap-1.5 text-[12.5px] text-muted-foreground">
              <span aria-hidden className={cn("size-3 rounded-[4px]", LEGEND[s])} />
              {SAYS[s]}
            </span>
          ))}
      </div>
      <section
        ref={ref}
        aria-label={`${title}, hour by hour`}
        // biome-ignore lint/a11y/noNoninteractiveTabindex: without it nobody can scroll here with a keyboard
        tabIndex={0}
        className="overflow-x-auto border-t border-border"
      >
        <div className="relative" style={{ width: label + canvas + 12 }}>
          <div aria-hidden className="pointer-events-none absolute inset-y-0" style={{ left: label, width: canvas }}>
            <div className="hatch absolute inset-y-0 end-0" style={{ left: at }} />
            {marks.map((h) => (
              <span
                key={h}
                className="absolute top-9 bottom-0 w-px bg-border/70"
                style={{ left: ((h - from) / (until - from)) * canvas }}
              />
            ))}
          </div>
          <div className="relative flex h-9">
            {narrow ? null : (
              <div
                className="sticky start-0 z-20 flex shrink-0 items-center bg-card ps-5 text-[12.5px] text-muted-foreground"
                style={{ width: label }}
              >
                Who
              </div>
            )}
            <div aria-hidden className="relative" style={{ width: canvas }}>
              {marks.slice(0, -1).map((h) => {
                const left = ((h - from) / (until - from)) * canvas;
                return Math.abs(left - at) < 52 ? null : (
                  <span
                    key={h}
                    className={cn(
                      "absolute top-2.5 text-xs whitespace-nowrap text-muted-foreground",
                      h > from ? "-translate-x-1/2" : "ps-1",
                    )}
                    style={{ left }}
                  >
                    {clock.hour.format(h)}
                  </span>
                );
              })}
            </div>
          </div>
          <ul className="relative">
            {day.lanes.map((lane) => (
              <Line
                key={lane.key}
                lane={lane}
                placed={place(lane.blocks, from, until, canvas, now)}
                to={to(lane)}
                opens={opens}
                label={label}
                narrow={narrow ? width : 0}
                time={(iso) => clock.minute.format(new Date(iso))}
              />
            ))}
          </ul>
          <div
            className="pointer-events-none absolute inset-y-0 z-10 w-0.5 -translate-x-1/2 bg-primary"
            style={{ left: label + at }}
          >
            <span className="absolute top-1.5 left-1/2 -translate-x-1/2 rounded-md bg-primary px-1.5 py-0.5 text-xs font-medium whitespace-nowrap text-primary-foreground tabular">
              {clock.minute.format(now)}
            </span>
          </div>
        </div>
        {day.lanes.some((l) => l.blocks.length)
          ? null
          : (empty ?? <EmptyState title="Nothing yet today" body="What is done, under way and planned shows here." />)}
      </section>
    </Card>
  );
}

const LEGEND: Record<DayState, string> = {
  done: "bg-tone-blue-bg ring-1 ring-tone-blue-border",
  now: "bg-success-solid",
  planned: "border border-dashed border-muted-foreground/60",
  asked: "bg-tone-yellow-bg ring-1 ring-tone-yellow-border",
  late: "bg-destructive/20 ring-1 ring-destructive/40",
};

function Line({
  lane,
  placed,
  to,
  opens,
  label,
  narrow,
  time,
}: {
  lane: DayLane;
  placed: Placed[];
  to: string | null;
  opens: DayOpens;
  label: number;
  /** On a phone: how wide the screen is, and the name stands above its line. */
  narrow: number;
  time: (iso: string) => string;
}) {
  const rows = Math.max(1, ...placed.map((p) => p.row + 1));
  return (
    <li className={cn("border-t border-border", narrow ? "" : "flex")}>
      <div
        className={cn(
          "sticky start-0 z-20 shrink-0",
          narrow ? "border-b border-border/60 bg-card px-4 py-1" : "bg-card py-2 ps-3.5 pe-2",
        )}
        style={{ width: narrow || label }}
      >
        <Name lane={lane} to={to} small={!!narrow} />
      </div>
      <ul className="relative min-w-0 flex-1" style={{ height: rows * ROW + 10 }}>
        {placed.map((p) => (
          <Block key={p.block.key} p={p} lane={lane} opens={opens} time={time} />
        ))}
      </ul>
    </li>
  );
}

function Name({ lane, to, small }: { lane: DayLane; to: string | null; small: boolean }) {
  const of = (state: DayState) => lane.blocks.filter((b) => b.state === state).reduce((sum, b) => sum + b.n, 0);
  const [done, asked, planned] = [of("done"), of("asked"), of("planned")];
  const person = lane.kind === "projectx" || lane.kind === "us" || lane.kind === "team";
  const note =
    lane.kind === "projectx"
      ? `Project X · ${whereabouts({ here: !!lane.here, last_here: lane.last_here ?? null, away: lane.away })}`
      : lane.kind === "us"
        ? lane.waiting
          ? `${formatNumber(lane.waiting)} waiting for them`
          : lane.key === "nobody"
            ? "Needs someone"
            : whereabouts({ here: !!lane.here, last_here: lane.last_here ?? null, away: lane.away })
        : lane.kind === "team"
          ? "Your team"
          : lane.kind === "meetings"
            ? lane.blocks.length === 1
              ? "1 today"
              : `${formatNumber(lane.blocks.reduce((sum, b) => sum + b.n, 0))} today`
            : done
              ? `${formatNumber(done)} done`
              : asked
                ? `${formatNumber(asked)} asked for a yes`
                : planned
                  ? `${formatNumber(planned)} planned`
                  : "Nothing done yet";
  const size = small ? 24 : 30;
  const mark =
    lane.key === "nobody" ? (
      <span
        aria-hidden
        className="flex shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground"
        style={{ width: size, height: size }}
      >
        <UserRoundX className="size-4" />
      </span>
    ) : person ? (
      <PersonMark name={lane.name} here={lane.kind === "team" ? undefined : lane.here} size={size} />
    ) : lane.kind === "meetings" ? (
      <span
        aria-hidden
        className="flex shrink-0 items-center justify-center rounded-lg bg-muted text-foreground/70"
        style={{ width: size, height: size }}
      >
        <CalendarDays className="size-4" />
      </span>
    ) : lane.kind === "agent" ? (
      <AgentMark agent={lane.key} size={size} />
    ) : (
      <DepartmentMark department={lane.key} size={size} />
    );
  const inner = (
    <>
      {mark}
      <span className={cn("min-w-0 flex-1", small && "flex items-baseline gap-2")}>
        <span className="block truncate text-[13px] leading-[18px] font-medium">{lane.name}</span>
        <span className="block truncate text-xs leading-4 text-muted-foreground">{note}</span>
      </span>
    </>
  );
  const box = "flex min-h-8 items-center gap-2.5 rounded-lg px-1.5";
  return to ? (
    <Link to={to as string} className={cn(box, "transition-colors hover:bg-muted pointer-coarse:min-h-10")}>
      {inner}
    </Link>
  ) : (
    <div className={box}>{inner}</div>
  );
}

function Block({ p, lane, opens, time }: { p: Placed; lane: DayLane; opens: DayOpens; time: (iso: string) => string }) {
  const [open, setOpen] = useState(false);
  const b = p.block;
  const agent = b.agents[0]?.key;
  const when = b.start === b.end ? time(b.start) : `${time(b.start)} to ${b.state === "now" ? "now" : time(b.end)}`;
  const words = (
    <span className="block min-w-0 text-start">
      <span
        className={cn(
          "block truncate text-[12.5px] leading-4 font-medium",
          b.state === "planned" ? "text-muted-foreground" : "text-foreground",
        )}
      >
        {b.title}
      </span>
      {b.note ? <span className="block truncate text-xs leading-4 text-muted-foreground">{b.note}</span> : null}
    </span>
  );
  return (
    <li
      className="absolute transition-[left,width,top] duration-300 hover:z-[1]"
      style={{ left: p.left, top: 5 + p.row * ROW, width: p.width, height: BOX }}
    >
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button
            type="button"
            aria-label={`${b.title}${b.note ? `, ${b.note}` : ""}. ${SAYS[b.state]}, ${when}`}
            className={cn(
              "group relative flex h-full w-full animate-in items-center rounded-lg text-start transition-shadow hover:shadow-md focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring",
              LOOK[b.state],
              (b.state === "done" || b.state === "now") && (agent ? tileOf(agent) : "bg-muted ring-1 ring-border"),
            )}
          >
            {b.state === "now" ? (
              <span aria-hidden className="absolute inset-0 overflow-hidden rounded-lg">
                <span className="absolute inset-y-0 start-0 w-1/3 animate-sweep bg-gradient-to-r from-transparent via-card/70 to-transparent" />
              </span>
            ) : null}
            <span className="relative flex size-8 shrink-0 items-center justify-center">
              {agent ? (
                <AgentMark
                  agent={agent}
                  state={b.state === "asked" ? "needs_you" : b.state === "planned" ? "quiet" : undefined}
                  size={24}
                />
              ) : lane.kind === "meetings" ? (
                <CalendarDays aria-hidden className="size-4 text-foreground/70" />
              ) : (
                <Check aria-hidden className="size-4 text-foreground/70" />
              )}
            </span>
            {p.words === "inside" ? <span className="relative min-w-0 flex-1 pe-2">{words}</span> : null}
            {p.words === "after" || p.words === "before" ? (
              <span
                className={cn(
                  "absolute top-0",
                  p.words === "after" ? "start-full ps-2" : "end-full pe-2 [&_*]:text-end",
                )}
                style={{ width: p.room, maxWidth: "max-content" }}
              >
                {words}
              </span>
            ) : null}
            {b.state === "now" ? (
              <StateDot state="working" beat className="absolute -end-1 top-1/2 size-2 -translate-y-1/2" />
            ) : null}
          </button>
        </PopoverTrigger>
        <PopoverContent aria-label={b.title} align="start" className="w-80 max-w-[calc(100vw-2rem)] p-0">
          <div className="border-b border-border px-4 py-3">
            <p className="text-sm font-semibold [overflow-wrap:anywhere]">{b.title}</p>
            <p className="text-[13px] text-muted-foreground">
              {SAYS[b.state]}, {when}
            </p>
          </div>
          <ul className="max-h-72 overflow-y-auto p-1.5">
            {b.items.map((i, k) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: two pieces of work can share a minute and their words
              <li key={`${i.at}${k}`}>
                <Piece
                  i={i}
                  time={time}
                  open={opens(i)}
                  done={() => setOpen(false)}
                  person={lane.kind !== "agent" && lane.kind !== "department"}
                />
              </li>
            ))}
            {b.n > b.items.length ? (
              <li className="px-2.5 py-2 text-[13px] text-muted-foreground">
                And {formatNumber(b.n - b.items.length)} more
              </li>
            ) : null}
          </ul>
        </PopoverContent>
      </Popover>
    </li>
  );
}

const LOOK: Record<DayState, string> = {
  done: "",
  now: "ring-1 ring-success-solid/50",
  planned: "border border-dashed border-muted-foreground/50 bg-card/60",
  asked: "bg-tone-yellow-bg ring-1 ring-tone-yellow-border",
  late: "bg-destructive/10 ring-1 ring-destructive/40",
};

/** One piece of work in a block, as a line that opens it where it can be opened. */
function Piece({
  i,
  time,
  open,
  done,
  person,
}: {
  i: DayItem;
  time: (iso: string) => string;
  open: (() => void) | null;
  done: () => void;
  person: boolean;
}) {
  const inner = (
    <>
      {i.agent ? <AgentMark agent={i.agent} size={24} /> : null}
      <span className="min-w-0 flex-1">
        <span className="line-clamp-2 text-[13px] leading-[18px] font-medium [overflow-wrap:anywhere]">{i.title}</span>
        <span className="block truncate text-xs leading-4 text-muted-foreground">
          {[time(i.at), i.note || (person ? null : i.agent_title)].filter(Boolean).join(" · ")}
        </span>
      </span>
      {open ? <ChevronRight aria-hidden className="size-4 shrink-0 text-muted-foreground rtl:rotate-180" /> : null}
    </>
  );
  const row = "flex w-full min-h-11 items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-start";
  return open ? (
    <button
      type="button"
      onClick={() => {
        done();
        open();
      }}
      className={cn(row, "transition-colors hover:bg-muted")}
    >
      {inner}
    </button>
  ) : (
    <div className={row}>{inner}</div>
  );
}
