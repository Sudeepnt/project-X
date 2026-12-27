/** Free time: open slots inside working hours, clear of what is booked. Pick one to book it. */
import { CalendarSearch } from "lucide-react";
import { useState } from "react";
import { Loaded, Section, useTab } from "@/components/kit";
import { Button, EmptyState, Field, Input, Select, Switch } from "@/components/ui";
import { bpath, useApi } from "@/lib/queries";
import { startAt } from "./event-form";
import { Notice, SlotButtons } from "./parts";
import { addDays, daysBetween, isDay, minutesBetween, today } from "./time";
import type { EventStart, FreeTime, Hours } from "./types";
import { lengthLabel } from "./words";

const LENGTHS = [15, 30, 45, 60, 90, 120];
const TABS = ["calendar", "reminders", "free", "setup"] as const;

/** The rules the search follows, as one sentence. */
function rules(h: Hours): string {
  const gap =
    h.buffer_minutes > 0 ? `a gap of ${lengthLabel(h.buffer_minutes)} between meetings` : "no gap between meetings";
  const notice =
    h.min_notice_minutes > 0 ? `at least ${lengthLabel(h.min_notice_minutes)} of notice` : "no notice needed";
  return `Based on your working hours, ${gap} and ${notice}.`;
}

export function FreeTab({
  bid,
  zone,
  canEdit,
  onNew,
}: {
  bid: string;
  zone: string;
  canEdit: boolean;
  onNew: (start: EventStart) => void;
}) {
  const [, setTab] = useTab(TABS);
  const hours = useApi<Hours>(bpath(bid, "/calendar/settings"));
  const now = today(zone);
  const [length, setLength] = useState<number | null>(null);
  const [from, setFrom] = useState(now);
  const [to, setTo] = useState(addDays(now, 14));
  const [few, setFew] = useState(true);

  const minutes = length ?? hours.data?.default_duration_minutes ?? 30;
  const lengths = [...new Set([...LENGTHS, minutes])].sort((a, b) => a - b);
  const span = isDay(from) && isDay(to) ? daysBetween(from, to) : -1;
  const problem =
    span < 0
      ? "Pick both days."
      : span === 0
        ? "The last day must come after the first."
        : span > 61
          ? "Search at most two months at a time."
          : null;
  // The end day is included: the search runs to the start of the day after it.
  const path = problem
    ? null
    : bpath(
        bid,
        `/calendar/free?duration_minutes=${minutes}&start=${from}T00:00:00&end=${addDays(to, 1)}T00:00:00&limit=100${few ? "&per_day=3" : ""}`,
      );
  const free = useApi<FreeTime>(path);

  return (
    <Section
      title="Free time"
      subtitle="Open times inside your working hours, clear of everything booked. Pick one to book it."
    >
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Field label="How long">
          {(id) => (
            <Select id={id} value={minutes} onChange={(e) => setLength(Number(e.target.value))}>
              {lengths.map((m) => (
                <option key={m} value={m}>
                  {lengthLabel(m)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="From">
          {(id) => <Input id={id} type="date" value={from} onChange={(e) => setFrom(e.target.value)} />}
        </Field>
        <Field label="To" error={problem && span >= 0 ? problem : null}>
          {(id) => <Input id={id} type="date" value={to} onChange={(e) => setTo(e.target.value)} />}
        </Field>
        <div className="col-span-2 flex items-center gap-2 text-sm lg:col-span-1 lg:pt-6">
          <Switch label="Show up to three choices a day" checked={few} onCheckedChange={setFew} />
          <span>Up to three choices a day</span>
        </div>
      </div>
      {hours.data ? (
        <p className="mt-3 text-[13px] text-muted-foreground">
          {rules(hours.data)}{" "}
          <Button size="sm" variant="plain" className="text-[13px]" onClick={() => setTab("setup")}>
            Change your hours
          </Button>
        </p>
      ) : null}
      <div className="mt-4">
        {problem ? (
          <Notice>{problem}</Notice>
        ) : (
          <Loaded query={free} rows={2}>
            {(f) =>
              f.slots.length ? (
                <>
                  <SlotButtons
                    slots={f.slots}
                    zone={zone}
                    showEnd
                    onPick={(s) => {
                      if (canEdit) onNew(startAt(s.starts_at, zone, minutesBetween(s.starts_at, s.ends_at)));
                    }}
                  />
                  {f.slots.length >= 100 ? (
                    <p className="mt-3 text-[13px] text-muted-foreground">
                      These are the first hundred. Choose a shorter period to see the later ones.
                    </p>
                  ) : null}
                </>
              ) : (
                <EmptyState
                  icon={<CalendarSearch className="size-5" aria-hidden />}
                  title="No free time in these days"
                  body="Try a longer period or change your working hours."
                  action={<Button onClick={() => setTab("setup")}>Change your hours</Button>}
                />
              )
            }
          </Loaded>
        )}
      </div>
    </Section>
  );
}
