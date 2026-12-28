/** The week: seven columns on a laptop, a list of days on a phone. */

import { ChevronLeft, ChevronRight, Star } from "lucide-react";
import { useMemo, useState } from "react";
import { CardHere, useCard } from "@/components/review";
import { Badge, Button, PlatformMark } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDate, formatDateTime } from "@/lib/format";
import { gpath, useApi } from "@/lib/queries";
import type { ContentItem } from "@/lib/types";
import { LoadError, Loading } from "@/pages/system";
import { NEEDS_YOU, platformsOf, stateOf } from "./words";

interface CalendarData {
  items: ContentItem[];
  moments: { date: string; name: string; kind: string }[];
}

// The day in the person's own clock, as "2026-12-28".
const dayKey = (d: Date) => d.toLocaleDateString("en-CA");
const addDays = (day: string, n: number) => {
  const d = new Date(`${day}T12:00:00`);
  d.setDate(d.getDate() + n);
  return dayKey(d);
};
const noon = (day: string) => `${day}T12:00:00`;
const DOT: Record<string, string> = {
  good: "bg-success",
  warning: "bg-warning",
  critical: "bg-destructive",
  accent: "bg-brand",
  neutral: "bg-muted-foreground",
};

export function PostChip({ item, onOpen }: { item: ContentItem; onOpen: () => void }) {
  const s = stateOf(item.state);
  const time = item.planned_for ? formatDate(item.planned_for, { hour: "numeric", minute: "2-digit" }) : "";
  return (
    <button
      type="button"
      onClick={onOpen}
      className={cn(
        "w-full rounded-lg bg-card p-2.5 text-start shadow-xs ring-1 ring-border transition-shadow hover:shadow-md",
        NEEDS_YOU.has(item.state) && "ring-[color-mix(in_srgb,var(--warning)_45%,transparent)]",
      )}
    >
      <span className="flex flex-wrap items-center gap-1">
        <span className="text-xs whitespace-nowrap text-muted-foreground tabular max-lg:order-last max-lg:ms-auto lg:w-full">
          {time}
        </span>
        {platformsOf(item)
          .slice(0, 5)
          .map((p) => (
            <PlatformMark key={p} platform={p} size={16} />
          ))}
      </span>
      <span dir="auto" className="mt-1.5 line-clamp-2 text-[13px] leading-snug font-medium break-words">
        {item.title}
      </span>
      <span className="mt-1.5 flex items-center gap-1.5 text-xs text-foreground/80">
        <span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", DOT[s.tone])} />
        {s.word}
      </span>
    </button>
  );
}

export function PostCalendar({ bid, onOpen }: { bid: string; onOpen: (id: string) => void }) {
  const today = dayKey(new Date());
  const [start, setStart] = useState(today);
  // A day more on each side: the server counts days in its own clock, the page in the person's.
  const path = gpath(bid, `/content/calendar?start=${addDays(start, -1)}&days=9`);
  const { data, isLoading, error } = useApi<CalendarData>(path, {
    refetchInterval: (d) => (d?.items.some((i) => i.state === "writing") ? 3_000 : 60_000),
  });
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i));
  const byDay = useMemo(() => {
    const out: Record<string, ContentItem[]> = {};
    for (const it of data?.items ?? []) {
      if (!it.planned_for || it.state === "archived") continue;
      const key = dayKey(new Date(it.planned_for));
      out[key] = [...(out[key] ?? []), it];
    }
    for (const list of Object.values(out))
      list.sort((a, b) => (a.planned_for ?? "").localeCompare(b.planned_for ?? ""));
    return out;
  }, [data]);
  if (error) return <LoadError error={error} />;
  const long = { day: "numeric", month: "long" } as const;
  return (
    <div>
      <div className="mb-4 flex items-center gap-1.5">
        <Button size="icon" variant="ghost" aria-label="The week before" onClick={() => setStart(addDays(start, -7))}>
          <ChevronLeft className="size-4" />
        </Button>
        <Button size="sm" onClick={() => setStart(today)}>
          Today
        </Button>
        <Button size="icon" variant="ghost" aria-label="The week after" onClick={() => setStart(addDays(start, 7))}>
          <ChevronRight className="size-4" />
        </Button>
        <span className="ms-1.5 text-sm font-medium">
          {formatDate(noon(start), long)} – {formatDate(noon(addDays(start, 6)), long)}
        </span>
      </div>
      {isLoading ? (
        <Loading rows={2} />
      ) : (
        <div className="grid gap-2 lg:grid-cols-7 lg:gap-0 lg:overflow-hidden lg:rounded-xl lg:bg-card lg:ring-1 lg:ring-border">
          {days.map((d) => {
            const items = byDay[d] ?? [];
            const moments = data?.moments.filter((m) => m.date === d) ?? [];
            const now = d === today;
            return (
              <section
                key={d}
                aria-label={formatDate(noon(d), { weekday: "long", ...long })}
                className={cn(
                  "min-w-0 border-border p-2 max-lg:rounded-xl max-lg:bg-card max-lg:ring-1 max-lg:ring-border lg:min-h-[440px] lg:not-first:border-s",
                  now && "lg:bg-brand/[0.035]",
                )}
              >
                <div className="flex items-center gap-2 px-1 lg:-mx-2 lg:-mt-2 lg:mb-2 lg:justify-center lg:border-b lg:border-border lg:bg-muted/50 lg:py-2">
                  <span className={cn("eyebrow", now ? "text-foreground" : "text-muted-foreground")}>
                    {now ? "Today" : formatDate(noon(d), { weekday: "short" })}
                  </span>
                  <span
                    className={cn(
                      "flex h-6 min-w-6 items-center justify-center rounded-md px-1 text-[13px] font-semibold tabular",
                      now && "bg-brand-fill text-white",
                    )}
                  >
                    {formatDate(noon(d), { day: "numeric" })}
                  </span>
                  {!items.length ? (
                    <span className="ms-auto text-xs text-muted-foreground lg:hidden">Nothing planned</span>
                  ) : null}
                </div>
                {moments.map((m) => (
                  <div key={m.name} className="mt-1 flex items-center gap-1 px-1 text-xs text-warning" title={m.name}>
                    <Star aria-hidden className="size-3 shrink-0" />
                    <span className="truncate">{m.name}</span>
                  </div>
                ))}
                {items.length ? (
                  <div className="mt-2 space-y-2">
                    {items.map((it) => (
                      <PostChip key={it.id} item={it} onOpen={() => onOpen(it.id)} />
                    ))}
                  </div>
                ) : null}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** One line of a list of posts. */
export function PostRow({ bid, item, onOpen }: { bid: string; item: ContentItem; onOpen: () => void }) {
  const s = stateOf(item.state);
  const marks = platformsOf(item);
  // Where only they can post it, the row itself is the way in and needs no buttons.
  const d = useCard(bid, item.card_id ?? Object.values(item.hand_cards)[0]);
  return (
    <div>
      <button
        type="button"
        onClick={onOpen}
        className="flex w-full items-center gap-3 px-4 py-3.5 text-start hover:bg-muted sm:gap-4 sm:px-5"
      >
        <span className="flex shrink-0 gap-1">
          {marks.slice(0, 3).map((p) => (
            <PlatformMark key={p} platform={p} size={22} />
          ))}
          {marks.length > 3 ? (
            <span className="self-center text-xs text-muted-foreground">+{marks.length - 3}</span>
          ) : null}
        </span>
        <span className="min-w-0 flex-1">
          <span dir="auto" className="line-clamp-2 text-sm font-medium break-words sm:line-clamp-1">
            {item.title}
          </span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
            {item.planned_for ? formatDateTime(item.planned_for) : "No time yet"}
            <Badge tone={s.tone} className="sm:hidden">
              {s.word}
            </Badge>
          </span>
        </span>
        <Badge tone={s.tone} className="hidden sm:inline-flex">
          {s.word}
        </Badge>
      </button>
      {d?.choices?.may_send || d?.review?.with === "projectx" ? (
        <CardHere bid={bid} d={d} onReview={onOpen} className="-mt-1 px-4 pb-3.5 sm:px-5" />
      ) : null}
    </div>
  );
}
