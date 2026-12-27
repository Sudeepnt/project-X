/** Two quick ways in: one line in plain words, or a pasted letter that is read for its dates. */
import { BellPlus } from "lucide-react";
import { useState } from "react";
import { Button, Card, Field, Input, Sheet, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction } from "@/lib/queries";
import { calendarPaths, Notice } from "./parts";
import { dueLabel } from "./reminder-form";
import type { Captured, Reminder, ReminderStart } from "./types";
import { reminderKind, skippedWhy } from "./words";

/* ------------------------------------------------------------------ one line */

export function QuickBox({
  bid,
  zone,
  onOpen,
  onAskDay,
}: {
  bid: string;
  zone: string;
  onOpen: (reminderId: string) => void;
  /** Nothing with a day was found: finish it in the form, with the words already filled in. */
  onAskDay: (start: ReminderStart) => void;
}) {
  const [text, setText] = useState("");
  const [last, setLast] = useState<Captured | null>(null);
  // The person's own note: what is kept counts as theirs, not as something the AI team added.
  const note = (words: string) =>
    api.post<Captured>(bpath(bid, "/reminders/capture"), { text: words, own_words: true });
  const capture = useAction(note, {
    invalidate: calendarPaths(bid),
    onSuccess: (found) => {
      if (!found.created.length && !found.skipped.length) {
        setLast(null);
        onAskDay({ title: text.trim().slice(0, 200), why: "We did not find a day in that. Pick when it is due." });
        setText("");
        return;
      }
      setLast(found);
      if (found.created.length) setText("");
    },
  });
  const ready = text.trim().length >= 3;
  return (
    <Card className="mb-5 p-4">
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (ready && !capture.isPending) capture.mutate(text.trim());
        }}
      >
        <Field label="Remind me to" className="min-w-0 flex-1 basis-64">
          {(id) => (
            <Input
              id={id}
              maxLength={300}
              autoComplete="off"
              placeholder="Call the bank on Friday"
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          )}
        </Field>
        <Button
          type="submit"
          variant="primary"
          className="h-10"
          icon={<BellPlus className="size-4" aria-hidden />}
          loading={capture.isPending}
          disabled={!ready}
        >
          Remember it
        </Button>
      </form>
      {last ? (
        <div className="mt-3 space-y-1.5 text-sm" aria-live="polite">
          {last.created.map((r) => (
            <p key={r.id} className="flex flex-wrap items-center gap-x-2">
              <span>
                <span className="text-success">Saved.</span> <span className="font-medium">{r.title}</span>
                <span className="text-foreground/80">, due {dueLabel(r, zone)}</span>
              </span>
              <Button size="sm" variant="plain" onClick={() => onOpen(r.id)}>
                Change it
              </Button>
            </p>
          ))}
          {last.skipped.map((s) => (
            <p key={`${s.title}:${s.reason}`} className="text-foreground/80">
              Not saved: <span className="font-medium">{s.title}</span>. {skippedWhy(s.reason)}.
            </p>
          ))}
        </div>
      ) : null}
    </Card>
  );
}

/* ------------------------------------------------------------------ a pasted letter */

export function PasteSheet({
  bid,
  zone,
  open,
  onClose,
}: {
  bid: string;
  zone: string;
  open: boolean;
  onClose: () => void;
}) {
  const [text, setText] = useState("");
  const [found, setFound] = useState<Captured | null>(null);
  const read = useAction((words: string) => api.post<Captured>(bpath(bid, "/reminders/capture"), { text: words }), {
    invalidate: calendarPaths(bid),
    onSuccess: (r) => {
      setFound(r);
      if (r.created.length) setText("");
    },
  });
  const close = () => {
    setFound(null);
    onClose();
  };
  const ready = text.trim().length >= 3;
  return (
    <Sheet
      open={open}
      onOpenChange={(o) => !o && close()}
      title="Find the dates in a letter"
      subtitle="Paste an email, a bill or a renewal notice. What has a date and is worth remembering becomes a reminder."
    >
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (ready && !read.isPending) read.mutate(text.trim());
        }}
      >
        <Field label="The text" hint="Nothing is sent to anyone. Passwords and card numbers are never kept.">
          {(id) => (
            <Textarea
              id={id}
              className="min-h-44"
              maxLength={12000}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Your domain renews on 12 March 2027 ..."
            />
          )}
        </Field>
        <div className="flex justify-end">
          <Button type="submit" variant="primary" loading={read.isPending} disabled={!ready}>
            Find dates
          </Button>
        </div>
      </form>
      {found ? (
        <div className="mt-5 space-y-4" aria-live="polite">
          {found.created.length ? (
            <div>
              <p className="text-sm font-semibold">
                {found.created.length === 1 ? "Added 1 reminder" : `Added ${found.created.length} reminders`}
              </p>
              <p className="text-[13px] text-muted-foreground">Fix a name here if it reads oddly.</p>
              <ul className="mt-2 space-y-2">
                {found.created.map((r) => (
                  <Found key={r.id} bid={bid} zone={zone} r={r} />
                ))}
              </ul>
            </div>
          ) : null}
          {found.skipped.length ? (
            <div>
              <p className="text-sm font-semibold">Left out</p>
              <ul className="mt-1 space-y-1 text-sm text-foreground/80">
                {found.skipped.map((s) => (
                  <li key={`${s.title}:${s.reason}`}>
                    <span className="font-medium text-foreground">{s.title}</span>: {skippedWhy(s.reason)}.
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {!found.created.length && !found.skipped.length ? (
            <Notice>We did not find a date worth remembering in this text.</Notice>
          ) : null}
        </div>
      ) : null}
    </Sheet>
  );
}

/** One reminder just found, with its name open for fixing. */
function Found({ bid, zone, r }: { bid: string; zone: string; r: Reminder }) {
  const [saved, setSaved] = useState(r.title);
  const [title, setTitle] = useState(r.title);
  const rename = useAction(() => api.patch<Reminder>(bpath(bid, `/reminders/${r.id}`), { title: title.trim() }), {
    invalidate: calendarPaths(bid),
    success: "Name saved",
    onSuccess: (x) => {
      setSaved(x.title);
      setTitle(x.title);
    },
  });
  const changed = !!title.trim() && title.trim() !== saved;
  return (
    <li className="rounded-xl bg-muted p-3">
      <div className="flex items-center gap-2">
        <Input
          aria-label="Name of the reminder"
          maxLength={200}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              if (changed && !rename.isPending) rename.mutate();
            }
          }}
        />
        {changed ? (
          <Button size="sm" variant="primary" loading={rename.isPending} onClick={() => rename.mutate()}>
            Save name
          </Button>
        ) : null}
      </div>
      <p className="mt-1.5 text-[13px] text-foreground/80">
        {reminderKind(r.kind)}, due {dueLabel(r, zone)}
      </p>
    </li>
  );
}
