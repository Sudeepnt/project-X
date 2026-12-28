/**
 * What is on the agents' desks: the real words of the latest piece of work of up to four of them, each in a small
 * window. Nothing is typed for show: a window says when it was last touched, and only one that runs now has a beat.
 */
import { AppWindow, Lock } from "lucide-react";
import type { ReactNode } from "react";
import { PlatformMark, platformLabel } from "@/components/ui";
import { cn } from "@/lib/cn";
import { timeAgo } from "@/lib/format";
import type { Screen } from "./data";
import { AgentMark, barColor, groundOf, StateDot } from "./marks";

export function Screens({ items, onOpen }: { items: Screen[]; onOpen: (s: Screen) => (() => void) | null }) {
  if (!items.length) return null;
  const live = items.filter((s) => s.live).length;
  return (
    <section aria-labelledby="on-their-desks" className="mt-6">
      <div className="mb-3 flex items-baseline gap-2">
        <AppWindow aria-hidden className="size-4 self-center text-muted-foreground" />
        <h2 id="on-their-desks" className="text-sm font-semibold">
          On their desks
        </h2>
        <p className="text-[13px] text-muted-foreground">
          {live ? `${live === 1 ? "1 is" : `${live} are`} working right now` : "The latest work of each, word for word"}
        </p>
      </div>
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {items.map((s) => {
          const open = onOpen(s);
          return (
            <li key={s.key} className="min-w-0">
              <Window s={s} open={open} />
              <p className="mt-2 flex items-center gap-2.5 px-0.5">
                <AgentMark agent={s.agent} size={28} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[13px] leading-[18px] font-medium">{s.agent_title}</span>
                  <span className="block truncate text-xs leading-4 text-muted-foreground">
                    {s.state}, {timeAgo(s.at)}
                  </span>
                </span>
                {s.live ? <StateDot state="working" beat /> : null}
              </p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Window({ s, open }: { s: Screen; open: (() => void) | null }) {
  const inside = (
    <span className="flex h-full flex-col overflow-hidden rounded-lg bg-card text-start shadow-md ring-1 ring-border">
      <span className="flex h-7 shrink-0 items-center gap-1.5 px-2.5 hairline-b">
        <span aria-hidden className="flex gap-1">
          {[0, 1, 2].map((i) => (
            <span key={i} className="size-[7px] rounded-full bg-accent" />
          ))}
        </span>
        {s.shape === "page" || (s.shape === "steps" && s.host) ? (
          <span className="mx-auto flex min-w-0 items-center gap-1 rounded-full bg-muted px-2 text-xs leading-[18px] text-muted-foreground">
            <Lock aria-hidden className="size-2.5 shrink-0" />
            <span className="truncate">{s.shape === "page" ? s.url.replace(/^https?:\/\//, "") : s.host}</span>
          </span>
        ) : (
          <span className="mx-auto min-w-0 truncate text-xs font-medium text-muted-foreground">{s.title}</span>
        )}
      </span>
      <span key={s.at} className="block min-h-0 flex-1 animate-in overflow-hidden px-3 py-2.5">
        <Inside s={s} />
      </span>
    </span>
  );
  const frame = "block h-[218px] w-full rounded-xl p-3 ring-1 ring-border";
  return open ? (
    <button
      type="button"
      onClick={open}
      aria-label={`Open: ${s.title}`}
      className={cn(
        frame,
        "transition-shadow hover:shadow-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
      )}
      style={{ background: groundOf(s.agent) }}
    >
      {inside}
    </button>
  ) : (
    <div className={frame} style={{ background: groundOf(s.agent) }}>
      {inside}
    </div>
  );
}

const small = "text-[12px] leading-[17px]";

function Inside({ s }: { s: Screen }): ReactNode {
  switch (s.shape) {
    case "post":
      return (
        <>
          <span className="mb-1.5 flex items-center gap-1.5 text-xs font-medium">
            <PlatformMark platform={s.platform} size={16} />
            {platformLabel(s.platform)}
            {s.also ? <span className="font-normal text-muted-foreground">and {s.also} more</span> : null}
          </span>
          {s.picture ? (
            <img src={s.picture} alt="" className="mb-1.5 h-[84px] w-full rounded-md object-cover" loading="lazy" />
          ) : null}
          <span className={cn(small, "whitespace-pre-line")}>{s.text}</span>
        </>
      );
    case "chat":
      return (
        <span className="flex h-full flex-col justify-end gap-1.5">
          {s.messages.map((m, i) => (
            <span
              // biome-ignore lint/suspicious/noArrayIndexKey: a conversation only grows at its end
              key={i}
              className={cn(
                "line-clamp-4 max-w-[88%] shrink-0 rounded-xl px-2.5 py-1.5",
                small,
                m.from === "us" ? "self-end bg-brand-fill text-white" : "self-start bg-muted",
              )}
            >
              {m.text}
            </span>
          ))}
        </span>
      );
    case "paper":
      return (
        <span className={cn("block", small)}>
          <span className="mb-1.5 block text-[13px] font-semibold">{s.title}</span>
          {s.rows.map((r) => (
            <span key={r.label} className="flex justify-between gap-3 border-t border-border py-1.5">
              <span className="min-w-0 truncate">{r.label}</span>
              <span className="shrink-0 tabular">{r.value}</span>
            </span>
          ))}
          {s.total ? (
            <span className="flex justify-between gap-3 border-t border-foreground/40 pt-1.5 font-semibold">
              <span>Total</span>
              <span className="tabular">{s.total}</span>
            </span>
          ) : null}
        </span>
      );
    case "steps":
      return (
        <span className={cn("flex h-full flex-col justify-center gap-2", small)}>
          <span className="text-[13px] font-semibold">{s.title}</span>
          <span className="text-muted-foreground">{s.done ? `Step ${s.done} of ${s.steps}` : `${s.steps} steps`}</span>
          <span aria-hidden className="flex gap-1">
            {Array.from({ length: Math.min(s.steps, 24) }, (_, i) => (
              <span
                // biome-ignore lint/suspicious/noArrayIndexKey: a step is its place
                key={i}
                className="h-1.5 flex-1 rounded-full bg-accent"
                style={i < s.done ? { background: barColor(s.agent) } : undefined}
              />
            ))}
          </span>
        </span>
      );
    case "page":
      return (
        <span className={cn("block", small)}>
          <span className="mb-1 block text-[13px] font-semibold">{s.title}</span>
          {s.lines.map((l) => (
            <span key={l} className="block border-t border-border py-1.5">
              {l}
            </span>
          ))}
        </span>
      );
    case "letter":
      return (
        <span className={cn("block", small)}>
          {s.subject ? (
            <span className="mb-1.5 block border-b border-border pb-1.5 font-semibold">{s.subject}</span>
          ) : null}
          <span className="whitespace-pre-line">{s.text}</span>
        </span>
      );
    default:
      return <span className={cn(small, "whitespace-pre-line")}>{s.text}</span>;
  }
}
