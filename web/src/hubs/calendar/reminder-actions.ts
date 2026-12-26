/** The three things done to a reminder from a row or from its sheet, with what to say afterwards. */
import { api } from "@/lib/api";
import { bpath, useAction } from "@/lib/queries";
import { calendarPaths } from "./parts";
import { addDays, dayLabel, dayOf, dayTimeLabel, minutesUntil, today, wall } from "./time";
import type { Reminder } from "./types";

export function useReminderActions(bid: string, zone: string, onDone?: () => void) {
  const invalidate = calendarPaths(bid);
  const done = useAction((r: Reminder) => api.post<Reminder>(bpath(bid, `/reminders/${r.id}/done`)), {
    invalidate,
    // A repeating reminder does not close: it moves on to its next date.
    success: (r) =>
      r.status === "active"
        ? `Done for this time. It is due again on ${dayLabel(dayOf(r.due_at, zone))}.`
        : "Marked as done",
    onSuccess: onDone,
  });
  const snooze = useAction(
    (v: { id: string; minutes: number }) =>
      api.post<Reminder>(bpath(bid, `/reminders/${v.id}/snooze`), { minutes: v.minutes }),
    {
      invalidate,
      success: (r) =>
        r.next_notify_at ? `We will remind you again on ${dayTimeLabel(r.next_notify_at, zone)}.` : "Saved",
    },
  );
  const dismiss = useAction((r: Reminder) => api.post<Reminder>(bpath(bid, `/reminders/${r.id}/dismiss`)), {
    invalidate,
    success: "Reminder removed",
    onSuccess: onDone,
  });
  return { done, snooze, dismiss };
}

export interface Later {
  key: string;
  label: string;
  minutes: number;
}

/** "Remind me later" choices, worked out on the business's clock. The server takes 5 minutes to 30 days. */
export function laterChoices(zone: string): Later[] {
  const now = wall(new Date(), zone);
  const day = today(zone);
  const out: Later[] = [{ key: "hour", label: "In 1 hour", minutes: 60 }];
  if (now.minutes < 17 * 60)
    out.push({ key: "evening", label: "This evening", minutes: minutesUntil(day, "18:00", zone) });
  out.push({ key: "tomorrow", label: "Tomorrow morning", minutes: minutesUntil(addDays(day, 1), "09:00", zone) });
  out.push({ key: "days", label: "In 3 days", minutes: 4320 });
  out.push({ key: "week", label: "Next week", minutes: 10080 });
  return out.filter((c) => c.minutes >= 5 && c.minutes <= 43200);
}
