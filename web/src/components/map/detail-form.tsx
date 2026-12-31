/** One detail of a thing: what it is called, what goes in it, and the few rules it can have. */
import { Plus, X } from "lucide-react";
import { useRef, useState } from "react";
import { Button, Field, Input, Select } from "@/components/ui";
import type { Choice, Detail, DetailType } from "../own/types";
import { TYPES } from "./edit";
import { More, Tick, Wrong } from "./parts";

export function DetailForm({
  detail,
  of,
  isNew,
  published,
  pending,
  error,
  onSave,
  onRemove,
  onCancel,
}: {
  detail: Detail;
  /** What it is a detail of. */
  of: string;
  isNew: boolean;
  published: boolean;
  pending: boolean;
  error: unknown;
  onSave: (d: Detail) => void;
  onRemove: () => void;
  onCancel: () => void;
}) {
  const [d, setD] = useState(detail);
  const set = (more: Partial<Detail>) => setD((x) => ({ ...x, ...more }));
  const about = d.type === "email" || d.type === "phone";
  const rare = d.unique || d.private || d.personal || !!d.hint;
  const save = () => {
    const choices = d.type === "choice" ? d.choices.filter((c) => c.title.trim() || c.hidden) : [];
    onSave({ ...d, title: d.title.trim(), choices, stands: d.type === "choice" && d.stands });
  };
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (d.title.trim() && !pending) save();
      }}
    >
      <Wrong error={error} />
      <Field label="What is it called?">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={60}
            autoFocus={isNew}
            placeholder="Case number, Court, Opened on"
            value={d.title}
            onChange={(e) => set({ title: e.target.value })}
          />
        )}
      </Field>
      <Field
        label="What goes in it?"
        hint={
          published ? "Changed only if everything filled in so far fits. You are told before publishing." : undefined
        }
      >
        {(id) => (
          <Select id={id} value={d.type} onChange={(e) => set({ type: e.target.value as DetailType })}>
            {TYPES.map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {d.type === "choice" ? (
        <>
          <Choices choices={d.choices} onChange={(choices) => set({ choices })} />
          <Tick
            checked={d.stands}
            onChange={(stands) => set({ stands })}
            label="This says where it stands"
            hint="Open, waiting, closed. It makes a board with a column for each."
          />
        </>
      ) : null}
      <Tick
        checked={d.required}
        onChange={(required) => set({ required })}
        label="Has to be filled in"
        hint={`Nobody can add ${/^[aeiou]/i.test(of) ? "an" : "a"} ${of.toLowerCase()} without it.`}
      />
      <More open={rare}>
        <Tick
          checked={d.unique}
          onChange={(unique) => set({ unique })}
          label="Different for each one"
          hint="A case number, for example: the same one can't be used twice."
        />
        <Tick
          checked={d.private}
          onChange={(on) => set({ private: on })}
          label="Only for the owner and admins"
          hint="Nobody else sees that it exists."
        />
        <Tick
          checked={d.personal || about}
          disabled={about}
          onChange={(personal) => set({ personal })}
          label="About a person"
          hint="It is cleared when that person asks to be forgotten."
        />
        <Field label="A hint under the field (optional)">
          {(id) => <Input id={id} maxLength={200} value={d.hint} onChange={(e) => set({ hint: e.target.value })} />}
        </Field>
      </More>
      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        {isNew ? (
          <span />
        ) : (
          <Button variant="ghost" onClick={onRemove}>
            Take it out
          </Button>
        )}
        <span className="flex gap-2">
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={pending} disabled={!d.title.trim()}>
            {isNew ? "Add detail" : "Save"}
          </Button>
        </span>
      </div>
    </form>
  );
}

function Choices({ choices, onChange }: { choices: Choice[]; onChange: (c: Choice[]) => void }) {
  const list = useRef<HTMLUListElement>(null);
  const shown = choices.map((c, i) => ({ c, i })).filter(({ c }) => !c.hidden);
  const rows = shown.length >= 2 ? shown : [...shown, ...Array.from({ length: 2 - shown.length }, () => null)];
  const add = () => {
    onChange([...choices, ...rows.filter((r) => !r).map(() => ({ key: "", title: "" })), { key: "", title: "" }]);
    setTimeout(() => {
      const fields = list.current?.querySelectorAll("input");
      fields?.[fields.length - 1]?.focus();
    }, 20);
  };
  return (
    <fieldset>
      <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">What can be chosen?</legend>
      <ul ref={list} className="space-y-1.5">
        {rows.map((r, n) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: a choice has no name of its own until it is saved
          <li key={n} className="flex items-center gap-1.5">
            <Input
              aria-label={`Choice ${n + 1}`}
              maxLength={60}
              placeholder={["Open", "Waiting", "Closed"][n] ?? ""}
              value={r?.c.title ?? ""}
              onChange={(e) => {
                const title = e.target.value;
                if (r) onChange(choices.map((x, i) => (i === r.i ? { ...x, title } : x)));
                else onChange([...choices, { key: "", title }]);
              }}
              onKeyDown={(e) => {
                if (e.key !== "Enter") return;
                e.preventDefault(); // Enter goes on to the next choice, not to saving
                add();
              }}
            />
            <Button
              variant="ghost"
              size="icon"
              aria-label={`Remove choice ${n + 1}`}
              disabled={!r}
              onClick={() => r && onChange(choices.filter((_, i) => i !== r.i))}
            >
              <X className="size-4" aria-hidden />
            </Button>
          </li>
        ))}
      </ul>
      <Button variant="ghost" size="sm" className="mt-1.5" icon={<Plus className="size-4" />} onClick={add}>
        Add a choice
      </Button>
    </fieldset>
  );
}
