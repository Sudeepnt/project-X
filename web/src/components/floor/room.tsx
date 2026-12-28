/**
 * One department at work: what it is for and what it learned, who works there and on what, its work as a board that
 * moves, and what is on the agents' desks. Picking an agent leaves only its cards. Used for the business itself and,
 * with fewer words, by our own people looking at a client.
 */
import { ArrowLeft, Check, Target } from "lucide-react";
import { type ReactNode, useMemo, useState } from "react";
import { cn } from "@/lib/cn";
import { formatNumber } from "@/lib/format";
import { Link } from "@/lib/nav";
import { Board, type BoardColumn, type Opens, type Ways, WORDS } from "./board";
import { COLUMNS, type ColumnKey, type FloorAgent, type Room, type WorkCard } from "./data";
import { AgentMark, DepartmentMark, PersonMark, StateDot } from "./marks";
import { Fresh, lineOf, PART, Tally, whereabouts } from "./parts";

export function RoomHead({
  mark,
  name,
  note,
  back,
  tallies,
  actions,
}: {
  mark: ReactNode;
  name: string;
  note: ReactNode;
  back: { to: string; label: string };
  tallies: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-5">
      <Link
        to={back.to as string}
        className="-ms-1.5 mb-2 inline-flex min-h-7 items-center gap-1.5 rounded-md px-1.5 text-[13px] font-medium text-muted-foreground hover:text-foreground pointer-coarse:min-h-10"
      >
        <ArrowLeft aria-hidden className="size-4 rtl:rotate-180" />
        {back.label}
      </Link>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        {mark}
        <div className="min-w-0 flex-1 basis-52">
          <h1 className="text-2xl leading-8 font-semibold tracking-[-0.02em]">{name}</h1>
          <p className="text-sm text-muted-foreground">{note}</p>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          {tallies}
          {actions}
        </div>
      </div>
    </header>
  );
}

/** The cards of one agent, or all of them. The agent's own counts are used where it has them: a column shows only its
 * first cards. */
export function columnsOf(
  room: Pick<Room, "columns" | "totals">,
  agent: Pick<FloorAgent, "key" | "needs_you" | "with_us" | "done_today"> | null,
  desk = false,
  rest?: string,
): BoardColumn[] {
  const words: Record<ColumnKey, { title: string; empty: string }> = desk
    ? {
        ...WORDS,
        with_us: { title: "With us", empty: "Nothing with us" },
        needs_you: { title: "Waits for them", empty: "Nothing waits for them" },
      }
    : WORDS;
  return COLUMNS.map((id) => {
    const cards = agent ? room.columns[id].filter((c) => c.agent === agent.key) : room.columns[id];
    const own = agent
      ? { needs_you: agent.needs_you, with_us: agent.with_us, done: agent.done_today, next: 0, working: 0 }[id] ||
        cards.filter((c) => !c.waits && !c.earlier).length
      : room.totals[id];
    return {
      id,
      ...words[id],
      tone: id === "needs_you" ? ("amber" as const) : undefined,
      rest: id === "needs_you" ? rest : undefined,
      total: own,
      outside: id !== "working" ? 0 : agent ? cards.filter((c) => c.waits).length : room.totals.outside,
      cards,
    };
  });
}

export function RoomView({
  room,
  back,
  opens,
  ways,
  cost,
  actions,
  desk,
  aside,
  rest,
  today,
  children,
}: {
  room: Room;
  back: { to: string; label: string };
  opens: Opens;
  /** What one can press on a card without opening it. */
  ways?: Ways;
  /** What those cost, under the name of the column that waits. */
  cost?: ReactNode;
  actions?: ReactNode;
  /** Our own people are looking at a client. */
  desk?: boolean;
  /** At the end of the column beside the board. */
  aside?: ReactNode;
  /** Where everything that waits for the business is. */
  rest?: string;
  /** The day by the hour, shown in place of the board when it is given. */
  today?: ReactNode;
  /** Under the board. */
  children?: ReactNode;
}) {
  const [agent, setAgent] = useState<string | null>(null);
  const picked = room.agents.find((a) => a.key === agent) ?? null;
  const columns = useMemo(() => columnsOf(room, picked, desk, rest), [room, picked, desk, rest]);
  const n = room.agents.length;
  return (
    <div>
      <RoomHead
        mark={<DepartmentMark department={room.key} size={44} />}
        name={room.name}
        note={[room.head, n === 1 ? "1 agent" : `${n} agents`].filter(Boolean).join(" · ")}
        back={back}
        tallies={
          <>
            <Tally state="working" n={room.working} beat={room.agents.some((a) => a.now)}>
              {room.working === 1 ? "agent working" : "agents working"}
            </Tally>
            <Tally state="with_us" n={room.with_us}>
              {desk ? "with us" : "with Project X"}
            </Tally>
            <Tally state="needs_you" n={room.needs_you}>
              {desk ? "wait for them" : room.needs_you === 1 ? "needs you" : "need you"}
            </Tally>
          </>
        }
        actions={actions}
      />
      <div className="grid gap-5 lg:grid-cols-[232px_minmax(0,1fr)]">
        <aside className="grid content-start gap-5 max-lg:order-2 sm:max-lg:grid-cols-2">
          <Purpose room={room} />
          <Workers agents={room.agents} picked={picked?.key ?? null} onPick={setAgent} desk={desk} />
          {room.our_people.length ? (
            <SideBlock title={desk ? "Who looks after them" : "From Project X"}>
              <ul className="space-y-2.5">
                {room.our_people.map((p) => (
                  <li key={p.id} className="flex items-center gap-2.5">
                    <PersonMark name={p.name} here={p.here} size={28} />
                    <span className="min-w-0">
                      <span className="block truncate text-[13px] leading-[18px] font-medium">{p.name}</span>
                      <span className="block truncate text-xs text-muted-foreground">
                        {p.here ? "Here now" : desk ? whereabouts(p) : PART[p.part]}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            </SideBlock>
          ) : null}
          {aside}
        </aside>
        <div className="min-w-0">
          {today}
          {picked && !today ? (
            <p className="mb-2.5 flex flex-wrap items-center gap-2 text-[13px]" aria-live="polite">
              <AgentMark agent={picked.key} state={picked.state} size={22} />
              <span>
                Only the work of <span className="font-medium">{picked.title}</span>
              </span>
              <button
                type="button"
                onClick={() => setAgent(null)}
                className="min-h-6 font-medium text-link hover:underline pointer-coarse:min-h-10"
              >
                Show everyone
              </button>
            </p>
          ) : null}
          {today ? null : <Board columns={columns} asOf={columns} opens={opens} ways={ways} note={cost} />}
          {children}
        </div>
      </div>
    </div>
  );
}

export function SideBlock({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 text-[13px] font-medium text-muted-foreground">{title}</h2>
      {children}
    </section>
  );
}

function Purpose({ room }: { room: Room }) {
  return (
    <div className="space-y-5">
      <SideBlock title={room.goal.set ? "Goal" : "What it is here for"}>
        <p className="flex items-start gap-2 text-[17px] leading-6 font-semibold tracking-[-0.015em] text-pretty">
          {room.goal.set ? <Target aria-hidden className="mt-1 size-4 shrink-0 text-brand" /> : null}
          {room.goal.text}
        </p>
      </SideBlock>
      {room.learned.length ? (
        <SideBlock title="What it learned">
          <ul className="space-y-2">
            {room.learned.map((l) => (
              <li key={l.text} className="flex animate-in items-start gap-2 text-[13px] leading-[18px]">
                <Check aria-hidden className="mt-0.5 size-3.5 shrink-0 text-success" />
                <span className="min-w-0 [overflow-wrap:anywhere]">
                  {l.text}
                  {l.new ? (
                    <span className="ms-1.5 rounded bg-success/12 px-1.5 text-xs font-medium text-success">New</span>
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
        </SideBlock>
      ) : null}
    </div>
  );
}

const RANK: Record<FloorAgent["state"], number> = { needs_you: 1, working: 0, with_us: 2, waiting: 3, quiet: 4 };

/** Who works here, the busy ones first; the ones with nothing on are one line until asked for. */
function Workers({
  agents,
  picked,
  onPick,
  desk,
}: {
  agents: FloorAgent[];
  picked: string | null;
  onPick: (key: string | null) => void;
  desk?: boolean;
}) {
  const [all, setAll] = useState(false);
  const order = [...agents].sort((a, b) => Number(b.now) - Number(a.now) || RANK[a.state] - RANK[b.state]);
  const busy = order.filter((a) => a.state !== "quiet");
  const shown = all || busy.length < 3 ? order : busy;
  const rest = order.length - shown.length;
  return (
    <SideBlock title="Working here">
      <ul className="-mx-1.5 space-y-0.5">
        {shown.map((a) => (
          <li key={a.key}>
            <button
              type="button"
              aria-pressed={picked === a.key}
              onClick={() => onPick(picked === a.key ? null : a.key)}
              className={cn(
                "flex w-full items-start gap-2.5 rounded-lg px-1.5 py-1.5 text-start transition-colors",
                picked === a.key ? "bg-muted ring-1 ring-border" : "hover:bg-muted/70",
              )}
            >
              <AgentMark agent={a.key} state={a.state} size={26} />
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5">
                  <span className="min-w-0 truncate text-[13px] leading-[18px] font-medium">{a.title}</span>
                  {a.now ? <StateDot state="working" beat className="size-1.5" /> : null}
                </span>
                <span
                  className={cn(
                    "line-clamp-2 text-xs leading-4 [overflow-wrap:anywhere]",
                    a.needs_you ? "text-warning" : "text-muted-foreground",
                  )}
                >
                  <Fresh
                    words={
                      a.needs_you
                        ? `${formatNumber(a.needs_you)} ${a.needs_you === 1 ? "waits" : "wait"} for ${desk ? "their" : "your"} yes`
                        : lineOf(a)
                    }
                  />
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      {rest || (all && busy.length >= 3) ? (
        <button
          type="button"
          onClick={() => setAll(!all)}
          className="mt-1 min-h-7 text-[13px] font-medium text-link hover:underline pointer-coarse:min-h-10"
        >
          {all ? "Only the busy ones" : `And ${rest} with nothing to do`}
        </button>
      ) : null}
    </SideBlock>
  );
}

/** Every card on a board that a plain yes answers. */
export const easyYes = (cards: WorkCard[]) => cards.filter((c) => c.can_yes && c.decision_id);
