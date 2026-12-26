/** Planning a meeting with someone, and writing down what was said in one. */
import { useEffect, useState } from "react";
import { FormSheet } from "@/components/kit";
import { Button, Field, Input, Select, Sheet, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction } from "@/lib/queries";
import { spath, touched } from "./data";
import { ownRecord, remindersPath } from "./links";
import { Go, Note, PersonPicker, personName } from "./parts";
import type { Deal, Meeting, Overview, Person } from "./types";
import { shiftDay } from "./words";

interface Planned {
  id: string;
  invite_decision_id: string | null;
  invite_state: string | null;
}

function plannedMessage(e: Planned): string {
  if (e.invite_state === "waiting") return "In your calendar. The invitation waits for your yes.";
  if (e.invite_state === "yours") return "In your calendar. Let them know yourself.";
  return "In your calendar. A brief is being prepared.";
}

export function PlanMeeting({
  bid,
  info,
  person,
  title: about,
  open,
  onClose,
}: {
  bid: string;
  info: Overview;
  person?: Person | null;
  title?: string;
  open: boolean;
  onClose: () => void;
}) {
  const [who, setWho] = useState<Person | null>(null);
  const [title, setTitle] = useState("");
  const [day, setDay] = useState("");
  const [time, setTime] = useState("11:00");
  const [minutes, setMinutes] = useState("30");
  const [place, setPlace] = useState("");
  const [invite, setInvite] = useState(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: a fresh form each time the sheet opens
  useEffect(() => {
    if (!open) return;
    setWho(person ?? null);
    setTitle(about ?? "");
    setDay(shiftDay(info.today, 1));
    setPlace("");
    setInvite(false);
  }, [open]);
  const save = useAction(
    (overlap: boolean) =>
      api.post<Planned>(bpath(bid, "/calendar/events"), {
        title: title.trim(),
        // No offset: the server reads it on the business's own clock.
        starts_at: `${day}T${time}:00`,
        duration_minutes: Number(minutes),
        location: place.trim() || undefined,
        contact_id: who?.id,
        attendees: invite && who?.email ? [{ email: who.email, name: who.name ?? undefined }] : [],
        allow_overlap: overlap,
      }),
    { invalidate: touched(bid), success: plannedMessage, onSuccess: onClose },
  );
  const taken = save.error && (save.error as Error & { code?: string }).code === "slot_taken";
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Plan a meeting"
      subtitle="It goes in your calendar, and a brief about them is ready before you meet."
      submit="Put it in the calendar"
      pending={save.isPending}
      disabled={!title.trim() || !who || !day || !time}
      onSubmit={() => save.mutate(false)}
    >
      <PersonPicker bid={bid} value={who} onChange={setWho} label="Who you are meeting" />
      <Field label="What it is about">
        {(id) => <Input id={id} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Day">
          {(id) => <Input id={id} type="date" min={info.today} value={day} onChange={(e) => setDay(e.target.value)} />}
        </Field>
        <Field label="Time">
          {(id) => <Input id={id} type="time" value={time} onChange={(e) => setTime(e.target.value)} />}
        </Field>
        <Field label="How long">
          {(id) => (
            <Select id={id} value={minutes} onChange={(e) => setMinutes(e.target.value)}>
              <option value="15">15 minutes</option>
              <option value="30">30 minutes</option>
              <option value="45">45 minutes</option>
              <option value="60">1 hour</option>
              <option value="90">1 hour 30</option>
              <option value="120">2 hours</option>
            </Select>
          )}
        </Field>
      </div>
      <Field label="Where" hint="A place, or a link for a call.">
        {(id) => <Input id={id} maxLength={300} value={place} onChange={(e) => setPlace(e.target.value)} />}
      </Field>
      {who?.email ? (
        <div className="flex items-center justify-between gap-4 rounded-[12px] bg-fill-2 px-3.5 py-2.5">
          <div>
            <p className="text-[14px] font-medium">Send them an invitation</p>
            <p className="text-[13px] text-muted">It waits for your yes before it goes out.</p>
          </div>
          <Switch checked={invite} onCheckedChange={setInvite} label="Send them an invitation" />
        </div>
      ) : null}
      {taken ? (
        <Note tone="warning">
          You already have something at that time.{" "}
          <button type="button" className="font-medium text-accent hover:underline" onClick={() => save.mutate(true)}>
            Plan it anyway
          </button>
        </Note>
      ) : null}
    </FormSheet>
  );
}

interface Saved {
  id: string;
  actions: { text: string }[];
  deal_id: string | null;
}

/** What was said. Lines that start with TODO become reminders, and the first one the deal's next step. */
export function NotesForm({
  bid,
  open,
  onClose,
  deal,
  meeting,
  person,
}: {
  bid: string;
  open: boolean;
  onClose: () => void;
  deal?: Deal;
  meeting?: Pick<Meeting, "id" | "title">;
  person?: Person;
}) {
  const [text, setText] = useState("");
  const [saved, setSaved] = useState<Saved | null>(null);
  useEffect(() => {
    if (open) {
      setText("");
      setSaved(null);
    }
  }, [open]);
  const save = useAction(
    () =>
      api.post<Saved>(spath(bid, "/notes"), {
        text: text.trim(),
        deal_id: deal?.id,
        event_id: meeting?.id,
        contact_id: person?.id,
      }),
    // The sheet itself says what was kept, so no message lies over its button.
    { invalidate: touched(bid), onSuccess: setSaved },
  );
  if (saved)
    return (
      <Sheet
        open={open}
        onOpenChange={(o) => !o && onClose()}
        title="Notes saved"
        footer={
          <Button variant="primary" onClick={onClose}>
            Done
          </Button>
        }
      >
        <div className="space-y-4 text-[14.5px]">
          {saved.actions.length ? (
            <>
              <p>
                {saved.actions.length === 1
                  ? "1 reminder was made for tomorrow morning:"
                  : `${saved.actions.length} reminders were made for tomorrow morning:`}
              </p>
              <ul className="list-disc space-y-1 ps-5">
                {saved.actions.map((a) => (
                  <li key={a.text}>{a.text}</li>
                ))}
              </ul>
              <p>
                <Go to={remindersPath(bid)}>See your reminders</Go>
              </p>
            </>
          ) : (
            <p>No reminders were made, because no line starts with TODO.</p>
          )}
          <Note>
            {saved.deal_id ? (
              deal ? (
                "They are kept with this deal."
              ) : (
                <>
                  They are kept with <Go to={ownRecord(bid, saved.deal_id)}>their open deal</Go>.
                </>
              )
            ) : (
              "They are kept with the person. There is no open deal to tie them to."
            )}
          </Note>
        </div>
      </Sheet>
    );
  const about = deal?.title ?? meeting?.title ?? (person ? personName(person) : undefined);
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add meeting notes"
      subtitle={about}
      submit="Save notes"
      pending={save.isPending}
      disabled={text.trim().length < 3}
      onSubmit={() => save.mutate()}
    >
      <Field
        label="What was said"
        hint="Start a line with TODO and it becomes a reminder for tomorrow morning. The first one becomes the deal's next step."
      >
        {(id) => (
          <Textarea
            id={id}
            autoFocus
            maxLength={50_000}
            className="min-h-56"
            placeholder={"They liked the dark roast.\nTODO: send a sample box"}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
        )}
      </Field>
    </FormSheet>
  );
}
