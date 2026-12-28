/**
 * A department's work as it moves: what comes next, what is under way, what our people have, what waits for the
 * business, and what is done. A card keeps its place in the eye: it flies from one column to the next (glide.ts).
 */
import { Check, Clock3 } from "lucide-react";
import { type ReactNode, useRef, useState } from "react";
import { useMedia } from "@/components/panelo/hooks/use-media";
import { cn } from "@/lib/cn";
import { formatDate, formatNumber, shortAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import type { ColumnKey, WorkCard } from "./data";
import { useGlide } from "./glide";
import { AgentMark, barColor, PersonMark } from "./marks";

export interface BoardColumn {
  id: string;
  title: string;
  /** What an empty column says. */
  empty: string;
  tone?: "amber";
  /** Where all of them are, when there are more than fit here. */
  rest?: string;
  total: number;
  /** Of these cards, the last ones wait for someone outside: how many there are in all. */
  outside?: number;
  cards: WorkCard[];
}

export const WORDS: Record<ColumnKey, { title: string; empty: string }> = {
  next: { title: "Next", empty: "Nothing planned" },
  working: { title: "Working", empty: "Nothing under way" },
  with_us: { title: "With Project X", empty: "Send our people anything that waits for you" },
  needs_you: { title: "Needs you", empty: "Nothing waits for you" },
  done: { title: "Done today", empty: "Nothing yet today" },
};

export type Opens = (card: WorkCard) => { onClick?: () => void; to?: string } | null;
/** What one can press on a card without opening it. */
export type Ways = (card: WorkCard) => ReactNode;

/** `asOf` is the answer the cards came in: a new one is when they may move. */
export function Board({
  columns,
  asOf,
  opens,
  ways,
  note,
}: {
  columns: BoardColumn[];
  asOf: unknown;
  opens: Opens;
  ways?: Ways;
  /** Under the name of the column that waits: what the buttons on its cards cost. */
  note?: ReactNode;
}) {
  const board = useRef<HTMLDivElement>(null);
  useGlide(board, asOf);
  const wide = useMedia("(min-width: 768px)");
  // On a phone the columns lie under each other, and what waits for the reader comes first.
  const order = wide ? columns : [...columns].sort((a, b) => Number(b.tone === "amber") - Number(a.tone === "amber"));
  return (
    <div className="-mx-1 overflow-x-auto px-1 pb-1">
      <div
        ref={board}
        className="relative grid gap-3 md:min-w-[860px]"
        style={wide ? { gridTemplateColumns: `repeat(${columns.length}, minmax(0, 1fr))` } : undefined}
      >
        {order.map((c) => (
          <Column key={c.id} c={c} opens={opens} ways={ways} note={c.tone ? note : null} wide={wide} />
        ))}
      </div>
    </div>
  );
}

const FEW = 4;

function Column({
  c,
  opens,
  ways,
  note,
  wide,
}: {
  c: BoardColumn;
  opens: Opens;
  ways?: Ways;
  note?: ReactNode;
  wide: boolean;
}) {
  const [all, setAll] = useState(false);
  const amber = c.tone === "amber" && c.total > 0;
  const cards = wide || all ? c.cards : c.cards.slice(0, FEW);
  // Where a second part of the column starts: what waits for someone outside, or what was done before today.
  const part = cards.findIndex((x) => (c.id === "done" ? x.earlier : c.outside && x.waits));
  const partName =
    c.id === "done" ? (part ? "Earlier" : "Earlier this week") : `Waiting for others: ${formatNumber(c.outside ?? 0)}`;
  const hidden = c.total + (c.outside ?? 0) - c.cards.length;
  return (
    <section
      aria-label={`${c.title}: ${c.total}`}
      className={cn(
        "flex min-w-0 flex-col rounded-xl ring-1 transition-colors duration-500 md:h-[clamp(320px,54vh,600px)]",
        amber ? "bg-tone-yellow-bg ring-tone-yellow-border" : "bg-muted/70 ring-border",
      )}
    >
      <h3
        className={cn(
          "flex items-center justify-between gap-2 px-3 pt-2.5 pb-2 text-[13px] font-semibold",
          amber && "text-tone-yellow-fg",
        )}
      >
        <span className="truncate">{c.title}</span>
        <span className={cn("font-medium tabular", !amber && "text-muted-foreground")}>{formatNumber(c.total)}</span>
      </h3>
      {note && c.cards.length ? <p className="-mt-1 px-3 pb-2 text-xs leading-4 text-foreground/75">{note}</p> : null}
      <ul data-column={c.id} tabIndex={wide ? 0 : undefined} className="flex-1 space-y-2 px-2 pb-2 md:overflow-y-auto">
        {cards.map((card, i) => (
          <li key={card.key} data-card={card.key}>
            {i === part ? (
              <p className={cn("px-1 pb-1.5 text-xs text-muted-foreground", i && "pt-1.5")}>{partName}</p>
            ) : null}
            <Piece card={card} amber={amber} done={c.id === "done"} opens={opens} foot={ways?.(card)} />
          </li>
        ))}
        {cards.length ? null : (
          <li className="px-1.5 py-2 text-[13px] leading-[18px] text-muted-foreground">{c.empty}</li>
        )}
        {wide || c.cards.length <= FEW || all ? null : (
          <li>
            <button
              type="button"
              onClick={() => setAll(true)}
              className="min-h-10 w-full rounded-lg text-[13px] font-medium text-link"
            >
              Show {formatNumber(c.cards.length - FEW)} more
            </button>
          </li>
        )}
        {hidden > 0 && c.id !== "done" && (wide || all) ? (
          <li className={cn("px-1.5 py-1 text-xs", amber ? "text-tone-yellow-fg" : "text-muted-foreground")}>
            {c.rest ? (
              <Link to={c.rest as string} className="font-medium underline underline-offset-2">
                And {formatNumber(hidden)} more
              </Link>
            ) : (
              `And ${formatNumber(hidden)} more`
            )}
          </li>
        ) : null}
      </ul>
    </section>
  );
}

/** When it is, said the way its kind of time asks for. */
function timeOf(c: WorkCard): string | null {
  if (!c.at) return null;
  if (c.when === "since") return shortAgo(c.at);
  if (c.when === "due") return `by ${formatDate(c.at)}`;
  return new Date(c.at).toDateString() === new Date().toDateString()
    ? formatDate(c.at, { hour: "numeric", minute: "2-digit" })
    : formatDate(c.at);
}

function Piece({
  card,
  amber,
  done,
  opens,
  foot,
}: {
  card: WorkCard;
  amber: boolean;
  done: boolean;
  opens: Opens;
  foot?: ReactNode;
}) {
  const way = opens(card);
  const time = timeOf(card);
  const paper = cn("rounded-[10px] bg-card shadow-xs ring-1", amber ? "ring-tone-yellow-border" : "ring-border");
  const lift =
    "transition-shadow hover:shadow-md hover:ring-foreground/20 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring";
  // With buttons of its own under it, the card is the paper and only its top half opens it.
  const look = cn("block w-full p-2.5 text-start", foot ? "rounded-[10px]" : paper, way && lift, foot && "shadow-none");
  const failed = card.outcome === "failed";
  const inside: ReactNode = (
    <>
      <span className="line-clamp-2 text-[13px] leading-[17px] font-medium [overflow-wrap:anywhere]">{card.title}</span>
      <span className="mt-1.5 flex items-center gap-1.5 text-xs leading-4 text-muted-foreground">
        <AgentMark agent={card.agent} size={18} />
        <span className="min-w-0 flex-1 truncate">{card.agent_title}</span>
        {time ? (
          <span className={cn("shrink-0 tabular", card.late && "font-medium text-destructive")}>
            {card.late && card.when === "due" ? `late, ${time}` : time}
          </span>
        ) : null}
      </span>
      {card.step && !(amber && !card.person) ? (
        <span
          className={cn(
            "mt-1.5 flex items-start gap-1 text-xs leading-4",
            done ? (failed ? "text-destructive" : "text-success") : "text-foreground/75",
          )}
        >
          {done && !failed ? <Check aria-hidden className="mt-px size-3.5 shrink-0" /> : null}
          {card.waits ? <Clock3 aria-hidden className="mt-0.5 size-3 shrink-0 text-muted-foreground" /> : null}
          <span className="line-clamp-2 min-w-0 [overflow-wrap:anywhere]">{card.step}</span>
        </span>
      ) : null}
      {card.person ? (
        <span className="mt-1.5 flex items-center gap-1.5 text-xs leading-4 font-medium">
          <PersonMark name={card.person.name} size={18} />
          <span className="min-w-0 truncate">
            {card.person.name}
            {card.person.side === "projectx" ? (
              <span className="font-normal text-muted-foreground"> · Project X</span>
            ) : null}
          </span>
        </span>
      ) : null}
      <Progress card={card} />
    </>
  );
  const face = way?.to ? (
    <Link to={way.to as string} className={look}>
      {inside}
    </Link>
  ) : way?.onClick ? (
    <button type="button" onClick={way.onClick} className={look}>
      {inside}
    </button>
  ) : (
    <div className={look}>{inside}</div>
  );
  if (!foot) return face;
  return (
    <div className={paper}>
      {face}
      <div className="px-2 pb-2">{foot}</div>
    </div>
  );
}

/** A bar only where the steps can be counted; a moving one only while it runs this very moment. */
function Progress({ card }: { card: WorkCard }) {
  const color = barColor(card.agent);
  if (card.of) {
    const share = Math.min(1, (card.done ?? 0) / card.of);
    return (
      <span
        role="progressbar"
        aria-label={card.title}
        aria-valuemin={0}
        aria-valuemax={card.of}
        aria-valuenow={card.done ?? 0}
        className="mt-2 block h-1 overflow-hidden rounded-full bg-accent"
      >
        <span
          className="block h-full rounded-full transition-[width] duration-700"
          style={{ width: `${share * 100}%`, background: color }}
        />
      </span>
    );
  }
  if (!card.live) return null;
  return (
    <span aria-hidden className="relative mt-2 block h-1 overflow-hidden rounded-full bg-accent">
      <span className="absolute inset-y-0 w-2/5 rounded-full motion-safe:animate-sweep" style={{ background: color }} />
    </span>
  );
}
