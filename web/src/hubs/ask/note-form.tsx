/** Tell it something, or correct what it knows. A correction keeps the earlier version. */
import { useState } from "react";
import { FormSheet } from "@/components/kit";
import { Field, Input, Select, Switch, Textarea } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { bpath, useAction } from "@/lib/queries";
import { NOTE_KINDS, noteKind, paths, plainMoment } from "./parts";
import type { Note } from "./types";

/**
 * The server files a note under a key and a second note with the same key replaces the first. People never see
 * the key, so a new note always gets one of its own; a correction sends back the one it has.
 */
const newKey = (kind: string, value: string) => {
  const words = value.toLowerCase().match(/[a-z0-9]+/g) ?? [];
  return [kind, ...words.slice(0, 6), Date.now().toString(36)].join("_").slice(0, 120);
};

export function NoteForm({
  bid,
  zone,
  note,
  onClose,
  onSaved,
}: {
  bid: string;
  zone?: string;
  /** The note being corrected; left out when adding. */
  note?: Note;
  onClose: () => void;
  onSaved: (saved: Note) => void;
}) {
  const had = note?.data?.due_at ? plainMoment(note.data.due_at, zone).day : "";
  const [kind, setKind] = useState(note?.kind ?? "preference");
  const [value, setValue] = useState(note?.value ?? "");
  const [due, setDue] = useState(had);
  const [everyone, setEveryone] = useState(note ? !note.user_id : false);
  const [pinned, setPinned] = useState(note?.pinned ?? false);
  const save = useAction(
    () =>
      api.post<Note>(paths(bid).notes, {
        kind,
        key: note?.key ?? newKey(kind, value),
        value: value.trim(),
        for_whole_business: everyone,
        pinned,
        ...(kind === "commitment" && due !== had ? { due_on: due || null } : {}),
      }),
    {
      invalidate: [paths(bid).notes, bpath(bid, "/reminders")],
      success: note ? "Changed" : "It will remember that",
      onSuccess: onSaved,
    },
  );
  /** What was refused is being put right: its message has done its work. */
  const fixing = () => (save.error ? save.reset() : undefined);
  const field = save.error instanceof ApiError ? save.error.extra.field : null;
  const error = save.error ? errorMessage(save.error) : null;
  const hint = NOTE_KINDS.find((k) => k.id === kind)?.hint;
  return (
    <FormSheet
      open
      onClose={onClose}
      title={note ? "Change what it knows" : "Tell it something"}
      subtitle={note ? "The earlier version is kept, so you can see what changed." : "One thing at a time works best."}
      submit={note ? "Save the change" : "Remember this"}
      pending={save.isPending}
      disabled={!value.trim()}
      onSubmit={() => save.mutate()}
    >
      {note ? null : (
        <Field label="What is it about?">
          {(id) => (
            <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
              {NOTE_KINDS.map((k) => (
                <option key={k.id} value={k.id}>
                  {k.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      <Field
        label={note ? noteKind(kind) : "What should it know?"}
        hint={hint}
        error={field === "due_on" ? null : error}
      >
        {(id) => (
          <Textarea
            id={id}
            required
            autoFocus={!!note}
            maxLength={500}
            value={value}
            onChange={(e) => {
              setValue(e.target.value);
              fixing();
            }}
          />
        )}
      </Field>
      {kind === "commitment" ? (
        <Field
          label="When is it due? (if there is a day)"
          hint="You get a reminder before that day, and it shows in your brief."
          error={field === "due_on" ? error : null}
        >
          {(id) => (
            <Input
              id={id}
              type="date"
              value={due}
              onChange={(e) => {
                setDue(e.target.value);
                fixing();
              }}
            />
          )}
        </Field>
      ) : null}
      {note ? null : (
        <Choice
          label="For everyone in the business"
          detail="Everyone in the business sees it, and the assistant uses it for all of them. Only an owner or admin can add these."
          checked={everyone}
          onChange={setEveryone}
        />
      )}
      <Choice
        label="Always keep in mind"
        detail="Used every time it helps you, not only when it seems to fit."
        checked={pinned}
        onChange={setPinned}
      />
    </FormSheet>
  );
}

function Choice({
  label,
  detail,
  checked,
  onChange,
}: {
  label: string;
  detail: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div>
        <p className="text-sm font-medium">{label}</p>
        <p className="text-[13px] text-muted-foreground">{detail}</p>
      </div>
      <Switch label={label} checked={checked} onCheckedChange={onChange} />
    </div>
  );
}
