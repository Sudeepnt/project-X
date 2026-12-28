/** The calendar itself: the week as a grid, or everything coming up as a list. */

import { Bell, CalendarDays, ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { useParam } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Badge, Button, Card, EmptyState, Segmented } from "@/components/ui";
import { cn } from "@/lib/cn";
import { bpath, useApi, useList } from "@/lib/queries";
import { Go, ListsLoaded, More, Notice, Pill, useNarrow } from "./parts";
import { useReminderActions } from "./reminder-actions";
import { bucketOf } from "./reminders";
import { addDays, dayLabel, dayName, dayOf, isDay, otherZone, timeLabel, today, weekStart, zoneName } from "./time";
import type { CalEvent, EventStart, Hours, Reminder } from "./types";
import { DayStrip, WeekGrid, weekDays } from "./week";
import {
  bookedBy,
  eventKind,
  importanceWord,
  inviteWord,
  peopleLine,
  reminderKind,
  repeatSays,
  waitsForYes,
  yoursToTell,
} from "./words";

const LIST_DAYS = 30;

export function CalendarTab({
  bid,
  zone,
  canEdit,
  onEvent,
  onReminder,
  onNew,
}: {
  bid: string;
  zone: string;
  canEdit: boolean;
  onEvent: (id: string) => void;
  onReminder: (id: string) => void;
  onNew: (start: EventStart) => void;
}) {
  const narrow = useNarrow();
  const [viewParam, setView] = useParam("view");
  // On a phone the list is what opens; the week is one tap away.
  const view = viewParam === "week" || viewParam === "list" ? viewParam : narrow ? "list" : "week";
  const [dayParam, setDay] = useParam("day");
  const now = today(zone);
  const anchor = isDay(dayParam) ? dayParam : now;
  const start = view === "week" ? weekStart(anchor) : anchor;
  const end = addDays(start, view === "week" ? 7 : LIST_DAYS);
  const fromToday = view === "list" && anchor === now;

  const events = useList<CalEvent>(bpath(bid, `/calendar/events?start=${start}T00:00:00&end=${end}T00:00:00`));
  // The list that starts today also carries what is already late; any other window only its own days.
  const reminders = useList<Reminder>(
    bpath(
      bid,
      `/reminders?status=active&source=person,agent&before=${end}T00:00:00${fromToday ? "" : `&after=${start}T00:00:00`}`,
    ),
  );
  const hours = useApi<Hours>(bpath(bid, "/calendar/settings"));
  const step = view === "week" ? 7 : LIST_DAYS;
  const go = (day: string | null) => setDay(day && day !== now ? day : null);
  const waiting = (events.rows ?? []).filter(waitsForYes);
  const yours = (events.rows ?? []).filter(yoursToTell);

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-x-2 gap-y-2">
        <Button
          size="icon"
          variant="ghost"
          aria-label={view === "week" ? "The week before" : "The 30 days before"}
          onClick={() => go(addDays(anchor, -step))}
        >
          <ChevronLeft className="size-4 rtl:rotate-180" aria-hidden />
        </Button>
        <Button size="sm" onClick={() => go(null)} disabled={anchor === now}>
          Today
        </Button>
        <Button
          size="icon"
          variant="ghost"
          aria-label={view === "week" ? "The week after" : "The 30 days after"}
          onClick={() => go(addDays(anchor, step))}
        >
          <ChevronRight className="size-4 rtl:rotate-180" aria-hidden />
        </Button>
        <h2 className="min-w-0 text-[16px] font-semibold tracking-[-0.01em]">
          {view === "week"
            ? `Week of ${dayLabel(start, { day: "numeric", month: "long", year: "numeric" })}`
            : fromToday
              ? "The next 30 days"
              : `30 days from ${dayLabel(start, { day: "numeric", month: "long", year: "numeric" })}`}
        </h2>
        <div className="ms-auto">
          <Segmented
            value={view}
            onChange={(v) => setView(v)}
            options={[
              { value: "week", label: "Week" },
              { value: "list", label: "List" },
            ]}
          />
        </div>
      </div>
      {otherZone(zone) ? (
        <p className="mb-3 text-[13px] text-muted-foreground">
          Times are on your business's clock ({zoneName(zone)}), not this device's.
        </p>
      ) : null}
      {waiting.length ? (
        <Notice tone="warning" className="mb-3">
          {waiting.length === 1
            ? "1 invitation here has not gone out: it waits for a yes."
            : `${waiting.length} invitations here have not gone out: they wait for a yes.`}{" "}
          {waiting.slice(0, 2).map((e) => (
            <div key={e.id} className="mt-2.5">
              {waiting.length > 1 ? <p className="mb-1 truncate font-medium">{e.title}</p> : null}
              <CardHere bid={bid} id={e.invite_decision_id} />
            </div>
          ))}
          {waiting.length > 2 ? (
            <p className="mt-2.5">
              <Go to={`/b/${bid}/decisions`}>See all of them</Go>
            </p>
          ) : null}
        </Notice>
      ) : null}

      {yours.length ? (
        <Notice className="mb-3">
          {yours.length === 1
            ? "1 invitation here is yours to send: you chose to send calendar invitations yourself."
            : `${yours.length} invitations here are yours to send: you chose to send calendar invitations yourself.`}{" "}
          <Go to={`/b/${bid}/decisions`}>Open your decisions</Go>
        </Notice>
      ) : null}

      <ListsLoaded lists={[events, reminders]} rows={4}>
        {() => {
          const evs = events.rows ?? [];
          const rems = reminders.rows ?? [];
          if (view === "week") {
            const days = weekDays(start);
            const busy = new Set([
              ...days.filter((d) => evs.some((e) => dayOf(e.starts_at, zone) <= d && dayOf(e.ends_at, zone) >= d)),
              ...rems.map((r) => dayOf(r.due_at, zone)),
            ]);
            return (
              <>
                {narrow ? <DayStrip days={days} picked={anchor} busy={busy} today={now} onPick={go} /> : null}
                <WeekGrid
                  days={narrow ? [anchor] : days}
                  events={evs}
                  reminders={rems}
                  hours={hours.data}
                  zone={zone}
                  canEdit={canEdit}
                  onEvent={onEvent}
                  onReminder={onReminder}
                  onNew={onNew}
                  onDay={(d) => {
                    setView("list");
                    go(d);
                  }}
                />
              </>
            );
          }
          return (
            <Agenda
              bid={bid}
              zone={zone}
              first={start}
              events={evs}
              reminders={rems}
              canEdit={canEdit}
              fromToday={fromToday}
              onEvent={onEvent}
              onReminder={onReminder}
              onNew={() => onNew({})}
            />
          );
        }}
      </ListsLoaded>
      <More list={events} />
      <More list={reminders} />
    </>
  );
}

/* ------------------------------------------------------------------ the list */

type Item =
  | { at: string; event: CalEvent; reminder?: undefined }
  | { at: string; reminder: Reminder; event?: undefined };

function Agenda({
  bid,
  zone,
  first,
  events,
  reminders,
  canEdit,
  fromToday,
  onEvent,
  onReminder,
  onNew,
}: {
  bid: string;
  zone: string;
  first: string;
  events: CalEvent[];
  reminders: Reminder[];
  canEdit: boolean;
  fromToday: boolean;
  onEvent: (id: string) => void;
  onReminder: (id: string) => void;
  onNew: () => void;
}) {
  const { done } = useReminderActions(bid, zone);
  const late = fromToday ? reminders.filter((r) => bucketOf(r, zone) === "overdue") : [];
  const rest = reminders.filter((r) => !late.includes(r));
  const days = new Map<string, Item[]>();
  const put = (day: string, item: Item) => days.set(day, [...(days.get(day) ?? []), item]);
  // Something that began before this window is listed on its first day.
  for (const e of events)
    put(dayOf(e.starts_at, zone) < first ? first : dayOf(e.starts_at, zone), { at: e.starts_at, event: e });
  for (const r of rest) put(dayOf(r.due_at, zone), { at: r.due_at, reminder: r });
  const sorted = [...days.entries()].sort(([a], [b]) => (a < b ? -1 : 1));

  if (!sorted.length && !late.length)
    return (
      <Card>
        <EmptyState
          icon={<CalendarDays className="size-5" aria-hidden />}
          title="Nothing booked in these 30 days"
          body="Add your first event, or ask your AI team to set up a meeting."
          action={
            canEdit ? (
              <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={onNew}>
                New event
              </Button>
            ) : null
          }
        />
      </Card>
    );

  const reminderRow = (r: Reminder, isLate: boolean) => (
    <li key={r.id} className="flex items-start gap-2 px-4 py-2.5 sm:px-5">
      <button
        type="button"
        onClick={() => onReminder(r.id)}
        className="-mx-2 flex min-w-0 flex-1 items-start gap-3 rounded-lg px-2 py-0.5 text-start hover:bg-muted focus-visible:bg-muted focus-visible:outline-none"
      >
        <span
          className={cn(
            "w-[4.75rem] shrink-0 pt-0.5 text-[13px] tabular",
            isLate ? "font-medium text-destructive" : "text-foreground/80",
          )}
        >
          {isLate
            ? dayName(dayOf(r.due_at, zone), zone, { day: "numeric", month: "short" })
            : r.all_day
              ? "All day"
              : timeLabel(r.due_at, zone)}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-start gap-1.5 text-sm font-medium">
            <Bell className="mt-1 size-3.5 shrink-0 text-muted-foreground" aria-hidden />
            <span className="min-w-0 break-words">{r.title}</span>
          </span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[13px] text-foreground/80">
            <span>Reminder: {reminderKind(r.kind).toLowerCase()}</span>
            {repeatSays(r.repeat) ? <span>{repeatSays(r.repeat)}</span> : null}
            {r.importance === "high" ? <Badge tone="critical">{importanceWord(r.importance)}</Badge> : null}
          </span>
        </span>
      </button>
      {canEdit ? (
        <Button
          size="sm"
          aria-label={`Done: ${r.title}`}
          loading={done.isPending && done.variables?.id === r.id}
          onClick={() => done.mutate(r)}
        >
          Done
        </Button>
      ) : null}
    </li>
  );

  const eventRow = (e: CalEvent) => {
    const invite = inviteWord(e);
    const people = peopleLine(e);
    const by = bookedBy(e.source);
    return (
      <li key={e.id}>
        <button
          type="button"
          onClick={() => onEvent(e.id)}
          className="flex w-full items-start gap-3 px-4 py-2.5 text-start hover:bg-muted focus-visible:bg-muted focus-visible:outline-none sm:px-5"
        >
          <span className="w-[4.75rem] shrink-0 pt-0.5 text-[13px] tabular text-foreground/80">
            <span className="block">{timeLabel(e.starts_at, zone)}</span>
            <span className="block text-muted-foreground">{timeLabel(e.ends_at, zone)}</span>
          </span>
          <span className="min-w-0 flex-1">
            <span className="block break-words text-sm font-medium">{e.title}</span>
            <span className="mt-0.5 flex flex-wrap gap-x-2.5 gap-y-0.5 text-[13px] text-foreground/80">
              {e.kind !== "meeting" ? <span>{eventKind(e.kind)}</span> : null}
              {e.location ? <span>{e.location}</span> : null}
              {people ? <span>With {people}</span> : null}
            </span>
            {invite || by ? (
              <span className="mt-1 flex flex-wrap gap-1.5">
                {invite ? <Pill word={invite} /> : null}
                {by ? <Pill word={{ label: by, tone: "neutral" }} /> : null}
              </span>
            ) : null}
          </span>
        </button>
      </li>
    );
  };

  return (
    <div className="space-y-4">
      {late.length ? (
        <Card className="overflow-hidden">
          <h3 className="px-4 pt-3 pb-1 text-[13px] font-semibold text-destructive sm:px-5">Overdue</h3>
          <ul className="divide-y divide-border" aria-label="Overdue">
            {late.map((r) => reminderRow(r, true))}
          </ul>
        </Card>
      ) : null}
      {sorted.map(([day, items]) => {
        const name = dayName(day, zone, { weekday: "long", day: "numeric", month: "long" });
        const plain = dayLabel(day, { weekday: "short", day: "numeric", month: "short" });
        return (
          <Card key={day} className="overflow-hidden">
            <h3 className="flex items-baseline gap-2 px-4 pt-3 pb-1 sm:px-5">
              <span className="text-sm font-semibold">{name}</span>
              {name !== dayLabel(day, { weekday: "long", day: "numeric", month: "long" }) ? (
                <span className="text-[13px] text-muted-foreground">{plain}</span>
              ) : null}
            </h3>
            <ul className="divide-y divide-border" aria-label={name}>
              {[...items]
                .sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : 0))
                .map((it) => (it.event ? eventRow(it.event) : reminderRow(it.reminder, false)))}
            </ul>
          </Card>
        );
      })}
    </div>
  );
}
