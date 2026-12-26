/** Calendar: what is booked, and what must not be forgotten. */
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { HubPage, useParam, useTab } from "@/components/kit";
import { Button, EmptyState, Skeleton } from "@/components/ui";
import { useNavigate, useParams } from "@/lib/nav";
import { bpath, useApi, useBid, useList } from "@/lib/queries";
import { CalendarTab } from "./calendar";
import { QuickBox } from "./capture";
import { EventForm } from "./event-form";
import { EventSheet } from "./event-sheet";
import { FreeTab } from "./free";
import { hub } from "./meta";
import { hubPath, usePlace } from "./parts";
import { NewReminder, ReminderSheet } from "./reminder-form";
import { needsYou, ownReminders, RemindersTab } from "./reminders";
import { SetupTab } from "./setup";
import type { CalEvent, EventStart, Reminder, ReminderStart } from "./types";

const TABS = ["calendar", "reminders", "free", "setup"] as const;

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  if (id) return <ById bid={bid} id={id} />;
  return <Hub bid={bid} />;
}

/**
 * /b/<business>/calendar/<id>: a notification or another area names a reminder or an event by its id alone.
 * Find which it is, then open it in the hub, where the address keeps it (?reminder= or ?event=).
 */
function ById({ bid, id }: { bid: string; id: string }) {
  const navigate = useNavigate();
  const reminder = useApi<Reminder>(bpath(bid, `/reminders/${id}`));
  const event = useApi<CalEvent>(reminder.error ? bpath(bid, `/calendar/events/${id}`) : null);
  const found = reminder.data ? "reminder" : event.data ? "event" : null;
  useEffect(() => {
    if (found === "reminder")
      navigate({ to: hubPath(bid) as string, search: { tab: "reminders", reminder: id } as never, replace: true });
    if (found === "event") navigate({ to: hubPath(bid) as string, search: { event: id } as never, replace: true });
  }, [found, bid, id, navigate]);
  if (reminder.error && event.error)
    return (
      <EmptyState
        title="This isn't here"
        body="The reminder or event this link points to could not be found. It may belong to another business."
        action={
          <Button variant="primary" onClick={() => navigate({ to: hubPath(bid) as string })}>
            Open the calendar
          </Button>
        }
      />
    );
  return (
    <div className="space-y-3" aria-busy>
      <Skeleton className="h-10 w-64" />
      <Skeleton className="h-40" />
    </div>
  );
}

function Hub({ bid }: { bid: string }) {
  const { zone, canEdit, isOwner } = usePlace(bid);
  const [, setTab] = useTab(TABS);
  const [eventId, setEventId] = useParam("event");
  const [reminderId, setReminderId] = useParam("reminder");
  const [newEvent, setNewEvent] = useState<EventStart | null>(null);
  const [newReminder, setNewReminder] = useState<ReminderStart | null>(null);
  const mine = useList<Reminder>(ownReminders(bid));

  if (!zone)
    return (
      <div className="space-y-3" aria-busy>
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-40" />
      </div>
    );

  const openEvent = (id: string) => setEventId(id);
  const openReminder = (id: string) => setReminderId(id);
  const bookNew = (start: EventStart) => {
    if (!canEdit) return;
    if (eventId) setEventId(null);
    setNewEvent(start);
  };

  return (
    <>
      <HubPage
        title={hub.title}
        subtitle="What is booked, and what must not be forgotten. Nobody outside your business is emailed without your yes."
        actions={
          canEdit ? (
            <>
              <Button onClick={() => setNewReminder({})}>New reminder</Button>
              <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => bookNew({})}>
                New event
              </Button>
            </>
          ) : null
        }
        tabs={[
          {
            id: "calendar",
            label: "Calendar",
            render: () => (
              <CalendarTab
                bid={bid}
                zone={zone}
                canEdit={canEdit}
                onEvent={openEvent}
                onReminder={openReminder}
                onNew={bookNew}
              />
            ),
          },
          {
            id: "reminders",
            label: "Reminders",
            count: mine.rows ? needsYou(mine.rows, zone) : null,
            render: () => (
              <RemindersTab
                bid={bid}
                zone={zone}
                canEdit={canEdit}
                onOpen={openReminder}
                onNew={() => setNewReminder({})}
              />
            ),
          },
          {
            id: "free",
            label: "Free time",
            render: () => <FreeTab bid={bid} zone={zone} canEdit={canEdit} onNew={bookNew} />,
          },
          {
            id: "setup",
            label: "Hours and calendars",
            render: () => <SetupTab bid={bid} canEdit={canEdit} isOwner={isOwner} />,
          },
        ]}
      >
        {canEdit ? <QuickBox bid={bid} zone={zone} onOpen={openReminder} onAskDay={setNewReminder} /> : null}
      </HubPage>

      <EventSheet
        bid={bid}
        zone={zone}
        id={eventId}
        canEdit={canEdit}
        onClose={() => setEventId(null)}
        onBookAgain={bookNew}
      />
      <ReminderSheet
        bid={bid}
        zone={zone}
        id={reminderId}
        canEdit={canEdit}
        onClose={() => setReminderId(null)}
        onOpenEvent={(id) => {
          setTab("calendar");
          // One change to the address at a time: the reminder closes, then the event opens.
          setReminderId(null);
          window.setTimeout(() => setEventId(id), 0);
        }}
      />
      <EventForm
        bid={bid}
        zone={zone}
        start={newEvent}
        onClose={() => setNewEvent(null)}
        onSaved={(e) => setEventId(e.id)}
      />
      <NewReminder bid={bid} zone={zone} start={newReminder} onClose={() => setNewReminder(null)} />
    </>
  );
}
