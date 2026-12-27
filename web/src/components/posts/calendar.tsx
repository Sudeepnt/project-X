/** The week: seven columns on a laptop, a list of days on a phone. */
import { ChevronLeft, ChevronRight, Star } from "lucide-react";
import { useMemo, useState } from "react";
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
  good: "bg-good",
  warning: "bg-warning",
  critical: "bg-critical",
  accent: "bg-accent",
  neutral: "bg-faint",
};

export function PostChip({ item, onOpen }: { item: ContentItem; onOpen: () => void }) {
  const s = stateOf(item.state);
  const time = item.planned_for ? formatDate(item.planned_for, { hour: "numeric", minute: "2-digit" }) : "";
  return (
    <button
      type="button"
      onClick={onOpen}
      className={cn(
        "w-full rounded-[12px] bg-surface p-2.5 text-start shadow-[var(--shadow-sm)] ring-1 ring-hairline transition-shadow hover:shadow-[var(--shadow-md)]",
        NEEDS_YOU.has(item.state) && "ring-[color-mix(in_srgb,var(--warning)_45%,transparent)]",
      )}
    >
      <span className="flex flex-wrap items-center gap-1">
        <span className="text-[12px] whitespace-nowrap text-muted tabular max-lg:order-last max-lg:ms-auto lg:w-full">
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
      <span className="mt-1.5 flex items-center gap-1.5 text-[12px] text-text-2">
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
        <span className="ms-1.5 text-[14px] font-medium">
          {formatDate(noon(start), long)} – {formatDate(noon(addDays(start, 6)), long)}
        </span>
      </div>
      {isLoading ? (
        <Loading rows={2} />
      ) : (
        <div className="grid gap-2 lg:grid-cols-7">
          {days.map((d) => {
            const items = byDay[d] ?? [];
            const moments = data?.moments.filter((m) => m.date === d) ?? [];
            const now = d === today;
            return (
              <section
                key={d}
                aria-label={formatDate(noon(d), { weekday: "long", ...long })}
                className={cn(
                  "min-w-0 rounded-card p-2 lg:min-h-80",
                  now ? "bg-panel ring-1 ring-hairline-strong" : "bg-fill-2",
                )}
              >
                <div className="flex items-baseline gap-2 px-1 lg:block">
                  <span className={cn("caps", now ? "text-text" : "text-muted")}>
                    {now ? "Today" : formatDate(noon(d), { weekday: "short" })}
                  </span>
                  <span className="text-[15px] font-semibold tabular lg:block lg:text-[18px]">
                    {formatDate(noon(d), { day: "numeric" })}
                  </span>
                  {!items.length ? (
                    <span className="ms-auto text-[12.5px] text-faint lg:hidden">Nothing planned</span>
                  ) : null}
                </div>
                {moments.map((m) => (
                  <div
                    key={m.name}
                    className="mt-1 flex items-center gap-1 px-1 text-[12px] text-warning"
                    title={m.name}
                  >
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
export function PostRow({ item, onOpen }: { item: ContentItem; onOpen: () => void }) {
  const s = stateOf(item.state);
  const marks = platformsOf(item);
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex w-full items-center gap-3 px-4 py-3.5 text-start hover:bg-fill-2 sm:gap-4 sm:px-5"
    >
      <span className="flex shrink-0 gap-1">
        {marks.slice(0, 3).map((p) => (
          <PlatformMark key={p} platform={p} size={22} />
        ))}
        {marks.length > 3 ? <span className="self-center text-[12px] text-muted">+{marks.length - 3}</span> : null}
      </span>
      <span className="min-w-0 flex-1">
        <span dir="auto" className="line-clamp-2 text-[14px] font-medium break-words sm:line-clamp-1">
          {item.title}
        </span>
        <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-muted">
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
  );
}
