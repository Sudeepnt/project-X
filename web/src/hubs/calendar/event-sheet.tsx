/** One event: everything about it, the invitation that may be waiting, and what can be done to it. */
import { useState } from "react";
import { Facts, Loaded } from "@/components/kit";
import { HandHere, WithUs } from "@/components/review";
import { Button, Field, Input, Sheet, Skeleton } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { bpath, gpath, useAction, useApi } from "@/lib/queries";
import type { Decision } from "@/lib/types";
import { recordPath } from "../registry";
import { EditForm } from "./event-edit";
import { hasPassed } from "./event-form";
import { calendarPaths, decisionPath, FreeTimes, Go, Notice, Pill, useLater } from "./parts";
import { dayOf, fullDay, localStamp, minutesBetween, otherZone, timeLabel, today, wall, zoneName } from "./time";
import type { CalEvent, Card, ContactLite, EventStart } from "./types";
import {
  bookedBy,
  eventKind,
  eventStatus,
  inviteWord,
  lengthLabel,
  personName,
  waitsForYes,
  yoursToTell,
} from "./words";

export function EventSheet({
  bid,
  zone,
  id,
  canEdit,
  onClose,
  onBookAgain,
}: {
  bid: string;
  zone: string;
  id: string | undefined;
  canEdit: boolean;
  onClose: () => void;
  onBookAgain: (start: EventStart) => void;
}) {
  const query = useApi<CalEvent>(id ? bpath(bid, `/calendar/events/${id}`) : null, { refetchInterval: 20_000 });
  const e = query.data;
  return (
    <Sheet
      open={!!id}
      onOpenChange={(o) => !o && onClose()}
      title={e?.title ?? "Event"}
      subtitle={e ? when(e, zone) : undefined}
    >
      {id ? (
        <Loaded query={query}>
          {(event) => (
            <EventBody
              key={`${event.id}:${event.starts_at}:${event.status}`}
              bid={bid}
              zone={zone}
              e={event}
              canEdit={canEdit}
              refetch={() => query.refetch()}
              onBookAgain={onBookAgain}
            />
          )}
        </Loaded>
      ) : null}
    </Sheet>
  );
}

/** "Monday 28 December 2026, 9:00 to 9:30", or both days when it runs over midnight. */
function when(e: CalEvent, zone: string): string {
  const start = `${fullDay(e.starts_at, zone)}, ${timeLabel(e.starts_at, zone)}`;
  if (dayOf(e.starts_at, zone) === dayOf(e.ends_at, zone)) return `${start} to ${timeLabel(e.ends_at, zone)}`;
  return `${start} to ${fullDay(e.ends_at, zone)}, ${timeLabel(e.ends_at, zone)}`;
}

function EventBody({
  bid,
  zone,
  e,
  canEdit,
  refetch,
  onBookAgain,
}: {
  bid: string;
  zone: string;
  e: CalEvent;
  canEdit: boolean;
  refetch: () => void;
  onBookAgain: (start: EventStart) => void;
}) {
  const [mode, setMode] = useState<"view" | "move" | "edit" | "cancel">("view");
  const later = useLater(refetch);
  const contact = useApi<ContactLite>(e.contact_id ? gpath(bid, `/contacts/${e.contact_id}`) : null);
  const contactLink = e.contact_id ? recordPath(bid, "contact", e.contact_id) : null;
  const cancel = useAction(() => api.post<CalEvent>(bpath(bid, `/calendar/events/${e.id}/cancel`)), {
    invalidate: calendarPaths(bid),
    success: (r) =>
      waitsForYes(r)
        ? "Cancelled. The people invited are told once you say yes."
        : yoursToTell(r)
          ? "Cancelled. Telling the people invited is yours to do."
          : "Event cancelled",
    onSuccess: () => setMode("view"),
  });
  const invite = inviteWord(e);
  const by = bookedBy(e.source);
  const live = e.status === "scheduled";
  const minutes = minutesBetween(e.starts_at, e.ends_at);
  const state = e.invite_state ?? (e.invite_decision_id ? "waiting" : null);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-1.5">
        {live ? null : <Pill word={eventStatus(e.status)} />}
        <Pill word={{ label: eventKind(e.kind), tone: "neutral" }} />
        {invite ? <Pill word={invite} /> : null}
        {by ? <Pill word={{ label: by, tone: "neutral" }} /> : null}
      </div>

      {e.invite_decision_id && (state === "waiting" || state === "yours") ? (
        <InviteCard bid={bid} id={e.invite_decision_id} yours={state === "yours"} canEdit={canEdit} onYes={later} />
      ) : null}
      {e.invite_decision_id && state === "sending" ? (
        <Notice>
          You said yes. The email is being sent now; this page shows "Invited" once it has gone.{" "}
          <Go to={decisionPath(bid, e.invite_decision_id)}>Open the card</Go>
        </Notice>
      ) : null}
      {e.invite_decision_id && state === "failed" && live ? (
        <Notice tone="critical">
          The email to the people invited could not be sent, so they have not been told.{" "}
          <Go to={decisionPath(bid, e.invite_decision_id)} className="font-medium underline underline-offset-4">
            See what went wrong
          </Go>
        </Notice>
      ) : null}
      {live && e.attendees.length > 0 && !state && !e.invited ? (
        <Notice>Nobody has been emailed about this event. Moving it asks again for your yes to invite them.</Notice>
      ) : null}
      {!live ? (
        <Notice>
          This event was cancelled and cannot be brought back.
          {canEdit ? (
            <>
              {" "}
              <Button size="sm" variant="plain" onClick={() => onBookAgain({ copy: e })}>
                Book it again at a new time
              </Button>
            </>
          ) : null}
        </Notice>
      ) : null}

      <Facts
        rows={[
          ["Starts", `${fullDay(e.starts_at, zone)}, ${timeLabel(e.starts_at, zone)}`],
          [
            "Ends",
            dayOf(e.starts_at, zone) === dayOf(e.ends_at, zone)
              ? timeLabel(e.ends_at, zone)
              : `${fullDay(e.ends_at, zone)}, ${timeLabel(e.ends_at, zone)}`,
          ],
          ["How long", minutes > 0 ? lengthLabel(minutes) : null],
          ["Whose clock", otherZone(zone) ? `Your business's (${zoneName(zone)})` : null],
          ["Where", e.location],
          [
            "Who is coming",
            e.attendees.length ? (
              <ul key="people" className="space-y-0.5">
                {e.attendees.map((p) => (
                  <li key={p.email}>
                    {personName(p)}
                    {p.name ? <span className="block text-[13px] text-muted-foreground">{p.email}</span> : null}
                  </li>
                ))}
              </ul>
            ) : (
              "Only you"
            ),
          ],
          [
            "Contact",
            e.contact_id ? (
              contactLink ? (
                <Go key="contact" to={contactLink}>
                  {contact.data
                    ? contact.data.company || contact.data.name || contact.data.email || "Open the contact"
                    : "Open the contact"}
                </Go>
              ) : (
                (contact.data?.company ?? contact.data?.name ?? contact.data?.email ?? null)
              )
            ) : null,
          ],
          [
            "Notes",
            e.description ? (
              <span key="notes" className="whitespace-pre-wrap">
                {e.description}
              </span>
            ) : null,
          ],
          ["Added", e.created_at ? timeAgo(e.created_at) : null],
        ]}
      />

      {live && canEdit && mode === "view" ? (
        <div className="flex flex-wrap gap-2 pt-1">
          <Button variant="primary" onClick={() => setMode("move")}>
            Move to another time
          </Button>
          <Button onClick={() => setMode("edit")}>Change the details</Button>
          <Button onClick={() => setMode("cancel")}>Cancel this event</Button>
        </div>
      ) : null}
      {live && mode === "move" ? (
        <MoveForm bid={bid} zone={zone} e={e} minutes={minutes} onClose={() => setMode("view")} />
      ) : null}
      {live && mode === "edit" ? <EditForm bid={bid} e={e} onClose={() => setMode("view")} /> : null}
      {live && mode === "cancel" ? (
        <Notice tone="warning">
          <p ref={intoView} className="font-medium">
            Cancel this event?
          </p>
          <p className="mt-0.5">
            {e.invited
              ? "It comes off your calendar and cannot be brought back. The people already invited are told once you say yes."
              : "It comes off your calendar and cannot be brought back. Nobody was emailed, so nobody is told."}
          </p>
          <div className="mt-2.5 flex flex-wrap gap-2">
            <Button size="sm" variant="danger" loading={cancel.isPending} onClick={() => cancel.mutate()}>
              Yes, cancel the event
            </Button>
            <Button size="sm" onClick={() => setMode("view")}>
              Keep it
            </Button>
          </div>
        </Notice>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------------ the invitation that waits for a yes */

function InviteCard({
  bid,
  id,
  yours,
  canEdit,
  onYes,
}: {
  bid: string;
  id: string;
  /** The founder keeps invitations to themselves: the card is a task of theirs, not an email waiting to go. */
  yours: boolean;
  canEdit: boolean;
  onYes: () => void;
}) {
  const card = useApi<Decision>(bpath(bid, `/decisions/${id}`));
  const yes = useAction(() => api.post<Card>(bpath(bid, `/decisions/${id}/approve`), {}), {
    invalidate: calendarPaths(bid),
    success: yours ? "Marked as done. Nobody was emailed from here." : "You said yes. The email is being sent now.",
    onSuccess: onYes,
  });
  if (card.data?.review?.with === "projectx") return <WithUs bid={bid} d={card.data} />;
  return (
    <Notice tone="warning">
      <p className="font-medium">{yours ? "Yours to do" : "Waiting for your yes"}</p>
      {card.data ? <p className="mt-0.5">{card.data.title}</p> : card.error ? null : <Skeleton className="mt-1 h-5" />}
      {yours ? (
        <p className="mt-0.5 text-[13px] text-foreground/80">
          You chose to send calendar invitations yourself, so nobody is emailed from here. Tell them, then mark it done.
        </p>
      ) : card.data?.if_no ? (
        <p className="mt-0.5 text-[13px] text-foreground/80">If you say no: {card.data.if_no}</p>
      ) : (
        <p className="mt-0.5 text-[13px] text-foreground/80">Nobody is emailed until you say yes.</p>
      )}
      <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-2">
        {canEdit ? (
          <Button size="sm" variant="primary" loading={yes.isPending} onClick={() => yes.mutate()}>
            {yours ? "I told them myself" : "Yes, send it"}
          </Button>
        ) : null}
        <Go to={decisionPath(bid, id)}>{yours ? "Open the card" : "Open the card to say no or see more"}</Go>
        {canEdit ? <HandHere bid={bid} d={card.data} /> : null}
      </div>
    </Notice>
  );
}

/* ------------------------------------------------------------------ move */

/** What opens below the facts is brought into view, so a small screen shows it without hunting. */
const intoView = (el: HTMLElement | null) => el?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });

function MoveForm({
  bid,
  zone,
  e,
  minutes,
  onClose,
}: {
  bid: string;
  zone: string;
  e: CalEvent;
  minutes: number;
  onClose: () => void;
}) {
  const from = wall(e.starts_at, zone);
  const oneDay = dayOf(e.starts_at, zone) === dayOf(e.ends_at, zone);
  const [day, setDay] = useState(from.day);
  const [time, setTime] = useState(from.time);
  const [endTime, setEndTime] = useState("");
  const [finding, setFinding] = useState(false);
  const body = (allowOverlap: boolean) => ({
    starts_at: localStamp(day, time),
    ...(endTime ? { ends_at: localStamp(day, endTime) } : {}),
    ...(allowOverlap ? { allow_overlap: true } : {}),
  });
  const move = useAction(
    (allowOverlap: boolean) =>
      api.post<CalEvent>(bpath(bid, `/calendar/events/${e.id}/reschedule`), body(allowOverlap)),
    {
      invalidate: calendarPaths(bid),
      success: (r) =>
        waitsForYes(r)
          ? "Moved. The people invited get the new time once you say yes."
          : yoursToTell(r)
            ? "Moved. Nobody is emailed: telling them the new time is yours to do."
            : "Moved",
      onSuccess: onClose,
    },
  );
  const taken = move.error instanceof ApiError && move.error.code === "slot_taken";
  const same = day === from.day && time === from.time && !endTime;
  const badEnd = !!endTime && endTime <= time;
  const canFind = minutes >= 5 && minutes <= 480;
  return (
    <form
      ref={intoView}
      className="space-y-3 rounded-xl bg-muted p-4"
      onSubmit={(ev) => {
        ev.preventDefault();
        if (!same && !badEnd && !move.isPending) move.mutate(false);
      }}
    >
      <p className="text-sm font-semibold">Move to another time</p>
      <div className="grid grid-cols-2 gap-3">
        <Field label="New day">
          {(id) => <Input id={id} type="date" required value={day} onChange={(ev) => setDay(ev.target.value)} />}
        </Field>
        <Field label="Starts at">
          {(id) => <Input id={id} type="time" required value={time} onChange={(ev) => setTime(ev.target.value)} />}
        </Field>
      </div>
      {oneDay ? (
        <Field
          label="Ends at"
          hint={`Leave empty to keep it ${lengthLabel(minutes)} long.`}
          error={badEnd ? "It must end after it starts." : null}
        >
          {(id) => (
            <Input
              id={id}
              type="time"
              className="max-w-40"
              value={endTime}
              onChange={(ev) => setEndTime(ev.target.value)}
            />
          )}
        </Field>
      ) : null}
      {hasPassed(day, time, zone) ? <Notice tone="warning">This time has already passed.</Notice> : null}
      {canFind ? (
        <div>
          <Button size="sm" variant="plain" onClick={() => setFinding((f) => !f)} aria-expanded={finding}>
            {finding ? "Hide the free times" : "Find a free time"}
          </Button>
          {finding ? (
            <div className="mt-2 rounded-xl bg-card p-3 ring-1 ring-border">
              <FreeTimes
                bid={bid}
                zone={zone}
                minutes={minutes}
                from={day >= today(zone) ? day : undefined}
                onPick={(s) => {
                  const w = wall(s.starts_at, zone);
                  setDay(w.day);
                  setTime(w.time);
                  setEndTime("");
                  setFinding(false);
                }}
              />
            </div>
          ) : null}
        </div>
      ) : null}
      {taken ? (
        <Notice tone="warning">
          <p className="font-medium">That time is taken.</p>
          <p className="mt-0.5">Something else is already booked then. Pick another time, or move it there anyway.</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {canFind ? (
              <Button size="sm" onClick={() => setFinding(true)}>
                Pick another time
              </Button>
            ) : null}
            <Button size="sm" loading={move.isPending} onClick={() => move.mutate(true)}>
              Move it anyway
            </Button>
          </div>
        </Notice>
      ) : null}
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Leave it where it is
        </Button>
        <Button type="submit" variant="primary" loading={move.isPending} disabled={same || badEnd}>
          Move the event
        </Button>
      </div>
    </form>
  );
}
