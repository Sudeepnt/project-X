/**
 * Everybody who works for the business on one page: you on top, then every department as a card with its agents, our
 * people among them, joined by thin lines. Coloured signs are at work, amber ones need a yes, grey ones have nothing
 * to do. What a card says about itself changes while you look.
 */
import { ChevronRight, Headset, Search, X } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { EmptyState, Input, Tip } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatNumber, sentence, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import type { Floor, FloorRoom, OurPerson, OwnPerson } from "./data";
import { AgentMark, DepartmentMark, PersonMark, StateDot } from "./marks";
import { Fresh, lineOf, Tally, whereabouts } from "./parts";

const card = "block w-full rounded-xl bg-card ring-1 ring-border";
const pressable =
  "transition-[box-shadow,translate] duration-200 hover:shadow-md hover:ring-foreground/20 motion-safe:hover:-translate-y-px focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

/** How many columns fit beside each other. */
function useColumns(narrowest = 226, most = 5) {
  const ref = useRef<HTMLDivElement>(null);
  const [n, setN] = useState(most);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const look = () => setN(Math.min(most, Math.max(1, Math.floor((el.clientWidth + 16) / (narrowest + 16)))));
    look();
    const seen = new ResizeObserver(look);
    seen.observe(el);
    return () => seen.disconnect();
  }, [narrowest, most]);
  return [ref, n] as const;
}

const has = (words: string, ...where: (string | null | undefined)[]) =>
  where.some((w) => w?.toLowerCase().includes(words));

export function OrgChart({
  floor,
  room,
  ours,
  top,
  desk,
}: {
  floor: Floor;
  /** Where a department opens. */
  room: (key: string) => string;
  /** Where the work of our people opens; left out where the reader is one of them. */
  ours?: string;
  /** The card at the top: the owner, or the client's business. */
  top: ReactNode;
  /** Read by our own people. */
  desk?: boolean;
}) {
  const [typed, setTyped] = useState("");
  const [box, columns] = useColumns();
  const words = typed.trim().toLowerCase();
  // The assistant and the business's own people stand beside the owner; a search lists them like the rest.
  const rooms = [...(words && floor.assistant ? [floor.assistant] : []), ...floor.departments]
    .map((d) => {
      if (!words || has(words, d.name, d.head)) return d;
      return { ...d, agents: d.agents.filter((a) => has(words, a.title, a.line)) };
    })
    .filter((d) => d.agents.length);
  const people = floor.projectx.people.filter((p) => !words || has(words, p.name, "project x", p.doing[0]?.title));
  const own = words ? floor.team.filter((p) => has(words, p.name, p.role)) : [];
  const cards: { key: string; node: ReactNode }[] = rooms.map((d) => ({
    key: d.key,
    node: <RoomCard d={d} to={room(d.key)} found={!!words} desk={desk} />,
  }));
  if (own.length) cards.unshift({ key: "team", node: <OwnCard people={own} /> });
  // Our people end the first row, so they are in view with the departments they work beside.
  if (!words || people.length) {
    const node = <OurCard floor={floor} people={people} to={ours} searching={!!words} />;
    cards.splice(Math.max(columns - 1, 0), 0, { key: "projectx", node });
  }
  const stacks = Array.from({ length: Math.min(columns, Math.max(cards.length, 1)) }, (_, c) =>
    cards.filter((_, i) => i % columns === c),
  );
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="relative w-full sm:w-72">
          <Search
            aria-hidden
            className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            placeholder="Find an agent or a person"
            aria-label="Find an agent, a department or a person"
            className="ps-9 pe-9"
          />
          {typed ? (
            <button
              type="button"
              aria-label="Clear"
              onClick={() => setTyped("")}
              className="absolute end-1.5 top-1/2 flex size-7 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <X className="size-4" aria-hidden />
            </button>
          ) : null}
        </div>
        <Key />
      </div>
      {words && !cards.length ? (
        <EmptyState title="Nobody by that name" body="Try a word from what they do, like “invoice” or “reviews”." />
      ) : (
        <div ref={box}>
          {words ? null : (
            <>
              {top}
              <span aria-hidden className="mx-auto block h-5 w-px bg-input" />
              {stacks.length > 1 ? (
                <span
                  aria-hidden
                  className="block h-px bg-input"
                  // From the middle of the first column to the middle of the last.
                  style={{ marginInline: `calc((100% - ${(stacks.length - 1) * 16}px) / ${stacks.length * 2})` }}
                />
              ) : null}
            </>
          )}
          <div
            className="grid gap-4"
            style={{ gridTemplateColumns: `repeat(${words ? columns : stacks.length}, minmax(0, 1fr))` }}
          >
            {stacks.map((stack, c) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: a column is its place
              <ul key={c} className="min-w-0">
                {stack.map(({ key, node }, i) => (
                  <li key={key}>
                    {words && !i ? null : (
                      <span
                        aria-hidden
                        className={cn("mx-auto block w-px bg-input", i ? "h-4" : stacks.length > 1 ? "h-5" : "h-0")}
                      />
                    )}
                    {node}
                  </li>
                ))}
              </ul>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function Key() {
  return (
    <p className="hidden items-center gap-4 text-[13px] text-muted-foreground md:flex">
      <span className="inline-flex items-center gap-1.5">
        <StateDot state="working" /> Working
      </span>
      <span className="inline-flex items-center gap-1.5">
        <StateDot state="needs_you" /> Needs you
      </span>
      <span className="inline-flex items-center gap-1.5">
        <StateDot state="with_us" /> With Project X
      </span>
      <span className="inline-flex items-center gap-1.5">
        <StateDot state="quiet" /> Nothing to do
      </span>
    </p>
  );
}

/** One department: who leads it, its agents as small signs, how many are at it, and what it is doing right now. */
function RoomCard({ d, to, found, desk }: { d: FloorRoom; to: string; found: boolean; desk?: boolean }) {
  const now = d.now;
  return (
    <Link to={to as string} className={cn(card, pressable, "group p-3.5")}>
      <span className="flex items-center gap-2.5">
        <DepartmentMark department={d.key} size={34} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm leading-5 font-semibold tracking-[-0.01em]">{d.name}</span>
          <span className="block truncate text-xs leading-4 text-muted-foreground">
            {found ? `${d.agents.length} found` : d.agents.length === 1 ? "1 agent" : `${d.agents.length} agents`}
            {d.done_today && !found ? ` · ${formatNumber(d.done_today)} done today` : ""}
          </span>
        </span>
        <ChevronRight
          aria-hidden
          className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 rtl:rotate-180"
        />
      </span>
      {found ? (
        <span className="mt-3 block space-y-1.5">
          {d.agents.slice(0, 6).map((a) => (
            <span key={a.key} className="flex items-start gap-2.5">
              <AgentMark agent={a.key} state={a.state} size={26} />
              <span className="min-w-0">
                <span className="block truncate text-[13px] leading-[18px] font-medium">{a.title}</span>
                <span className="line-clamp-2 text-xs leading-4 text-muted-foreground">{lineOf(a)}</span>
              </span>
            </span>
          ))}
        </span>
      ) : (
        <span className="mt-3 flex flex-wrap gap-1.5">
          {d.agents.map((a) => (
            <Tip
              key={a.key}
              content={
                <>
                  <span className="block font-medium">{a.title}</span>
                  <span className="block opacity-80">{lineOf(a)}</span>
                </>
              }
            >
              <span className="flex">
                <AgentMark agent={a.key} state={a.state} size={26} />
              </span>
            </Tip>
          ))}
        </span>
      )}
      <span className={cn("mt-3 flex min-h-5 flex-wrap items-center gap-x-3 gap-y-0.5", found && "hidden")}>
        <Tally state="working" n={d.working} beat={now?.now}>
          working
        </Tally>
        <Tally state="with_us" n={d.with_us}>
          {desk ? "with us" : "with Project X"}
        </Tally>
        <Tally state="needs_you" n={d.needs_you}>
          {desk ? "wait for them" : d.needs_you === 1 ? "needs you" : "need you"}
        </Tally>
        {d.working || d.with_us || d.needs_you ? null : (
          <span className="text-[13px] text-muted-foreground">Nothing to do right now</span>
        )}
      </span>
      {now && now.state !== "needs_you" && !found ? (
        <span className="mt-1.5 line-clamp-2 text-[12.5px] leading-[17px] text-muted-foreground">
          <span className="font-medium text-foreground/80">{now.title}</span> <Fresh words={lineOf(now)} />
        </span>
      ) : null}
    </Link>
  );
}

/** The business's own people a search found. */
function OwnCard({ people }: { people: OwnPerson[] }) {
  return (
    <div className={cn(card, "space-y-3 p-3.5")}>
      {people.map((p) => (
        <OwnRow key={p.id} p={p} />
      ))}
    </div>
  );
}

/** One of the business's own people: at their desk or not, and what they have in hand. */
export function OwnRow({ p }: { p: OwnPerson }) {
  const job = p.doing[0];
  return (
    <span className="flex items-start gap-2.5">
      <PersonMark name={p.name} here={p.here} size={28} />
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline justify-between gap-2">
          <span className="truncate text-[13px] leading-[18px] font-medium">{p.name}</span>
          <span className="shrink-0 text-xs text-muted-foreground">{whereabouts(p)}</span>
        </span>
        <span className="line-clamp-1 text-[12.5px] leading-[17px] text-muted-foreground">
          {job
            ? `${job.title}${p.in_hand > 1 ? `, and ${formatNumber(p.in_hand - 1)} more` : ""}`
            : p.answered_today
              ? `Answered ${formatNumber(p.answered_today)} today`
              : sentence(p.role)}
        </span>
      </span>
    </span>
  );
}

/** Our people at work for this business, as one more card on the chart. */
function OurCard({
  floor,
  people,
  to,
  searching,
}: {
  floor: Floor;
  people: OurPerson[];
  to?: string;
  searching: boolean;
}) {
  const p = floor.projectx;
  const inside = (
    <>
      <span className="flex items-center gap-2.5">
        <span
          aria-hidden
          className="flex size-[34px] shrink-0 items-center justify-center rounded-[10px] bg-primary text-primary-foreground"
        >
          <Headset className="size-[17px]" strokeWidth={1.8} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm leading-5 font-semibold tracking-[-0.01em]">Project X people</span>
          <span className="block truncate text-xs leading-4 text-muted-foreground">
            {people.length === 1 ? "1 person" : `${people.length} people`}
            {p.done_today ? ` · ${formatNumber(p.done_today)} done today` : ""}
          </span>
        </span>
        {to ? (
          <ChevronRight
            aria-hidden
            className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 rtl:rotate-180"
          />
        ) : null}
      </span>
      {people.length ? (
        <span className="mt-3 block space-y-2.5">
          {people.slice(0, searching ? 8 : 4).map((one) => {
            const job = one.doing[0];
            return (
              <span key={one.id} className="flex items-start gap-2.5">
                <PersonMark name={one.name} here={one.here} size={28} />
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline justify-between gap-2">
                    <span className="truncate text-[13px] leading-[18px] font-medium">{one.name}</span>
                    <span className="shrink-0 text-xs text-muted-foreground">
                      {one.here ? "Here now" : one.last_here ? timeAgo(one.last_here) : ""}
                    </span>
                  </span>
                  <span className="line-clamp-2 text-[12.5px] leading-[17px] text-muted-foreground">
                    <Fresh words={job ? `On it: ${job.title}` : doneLine(one)} />
                  </span>
                </span>
              </span>
            );
          })}
        </span>
      ) : (
        <span className="mt-3 block text-[13px] leading-[18px] text-muted-foreground">
          People who can review, answer and do things for you. Send them anything that waits for you.
        </span>
      )}
      <span className="mt-3 flex min-h-5 flex-wrap items-center gap-x-3">
        <Tally state="with_us" n={p.in_hand}>
          in hand
        </Tally>
        {p.waiting ? (
          <span className="text-[13px] text-muted-foreground tabular">{formatNumber(p.waiting)} in line</span>
        ) : null}
        {!p.in_hand && !p.waiting && people.length ? (
          <span className="text-[13px] text-muted-foreground">Nothing sent to them right now</span>
        ) : null}
      </span>
    </>
  );
  return to ? (
    <Link to={to as string} className={cn(card, pressable, "group p-3.5")}>
      {inside}
    </Link>
  ) : (
    <div className={cn(card, "p-3.5")}>{inside}</div>
  );
}

const doneLine = (p: OurPerson) =>
  p.done_today
    ? `${formatNumber(p.done_today)} done for you today`
    : p.done_week
      ? `${formatNumber(p.done_week)} done for you this week`
      : whereabouts(p);
