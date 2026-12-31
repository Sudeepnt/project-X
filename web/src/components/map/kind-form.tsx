/** A thing's own words: what one and several are called, what it is, and whose it is. */
import { useState } from "react";
import { Button, Field, Input, Select } from "@/components/ui";
import { guessMany } from "./edit";
import { More, Tick, Wrong } from "./parts";
import type { Editing, MapKind } from "./types";

export function KindForm({
  editing,
  kind,
  isNew,
  pending,
  error,
  onSave,
  onRemove,
  onCancel,
}: {
  editing: Editing;
  kind: MapKind;
  isNew: boolean;
  pending: boolean;
  error: unknown;
  onSave: (k: MapKind) => void;
  onRemove?: () => void;
  onCancel: () => void;
}) {
  const [k, setK] = useState(kind);
  const set = (more: Partial<MapKind>) => setK((x) => ({ ...x, ...more }));
  const one = k.title.trim().toLowerCase() || "case";
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!k.title.trim() || pending) return;
        const title = k.title.trim();
        onSave({ ...k, title, many: k.many.trim() || guessMany(title), name_label: k.name_label.trim() || "Name" });
      }}
    >
      <Wrong error={error} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="What is one of them called?">
          {(id) => (
            <Input
              id={id}
              required
              maxLength={60}
              autoFocus={isNew}
              placeholder="Case"
              value={k.title}
              onChange={(e) => set({ title: e.target.value })}
            />
          )}
        </Field>
        <Field label="And several of them?">
          {(id) => (
            <Input
              id={id}
              maxLength={60}
              placeholder={guessMany(k.title) || "Cases"}
              value={k.many}
              onChange={(e) => set({ many: e.target.value })}
            />
          )}
        </Field>
      </div>
      <Field label="What is it, in a few words? (optional)">
        {(id) => (
          <Input
            id={id}
            maxLength={200}
            placeholder="A matter you handle for a client"
            value={k.what}
            onChange={(e) => set({ what: e.target.value })}
          />
        )}
      </Field>
      <Field
        label="Which department does it belong to?"
        hint="A team member who is let into only some departments sees the things of those."
      >
        {(id) => (
          <Select id={id} value={k.department} onChange={(e) => set({ department: e.target.value })}>
            {editing.departments.map((d) => (
              <option key={d.key} value={d.key}>
                {d.title}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <More open={k.private || k.person || k.name_label !== "Name"}>
        <Field label={`What is the name of ${/^[aeiou]/.test(one) ? "an" : "a"} ${one} called?`}>
          {(id) => (
            <Input
              id={id}
              maxLength={60}
              placeholder="Name"
              value={k.name_label}
              onChange={(e) => set({ name_label: e.target.value })}
            />
          )}
        </Field>
        <Tick
          checked={k.person}
          onChange={(person) => set({ person })}
          label="Its name is a person's name"
          hint="It is cleared when that person asks to be forgotten."
        />
        <Tick
          checked={k.private}
          onChange={(on) => set({ private: on })}
          label="Only for the owner and admins"
          hint="Nobody else sees that it exists."
        />
      </More>
      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        {onRemove ? (
          <Button variant="ghost" onClick={onRemove}>
            Take it out
          </Button>
        ) : (
          <span />
        )}
        <span className="flex gap-2">
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={pending} disabled={!k.title.trim()}>
            {isNew ? "Add it" : "Save"}
          </Button>
        </span>
      </div>
    </form>
  );
}
