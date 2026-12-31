/** One link between two things, with what each end calls it. */
import { useState } from "react";
import { Button, Field, Input, Select } from "@/components/ui";
import { drawn, nameOf, newLink, shownKinds } from "./edit";
import { More, Tick, Wrong } from "./parts";
import type { Editing, MapLink } from "./types";

const low = (s: string) => s.toLowerCase();
const a = (s: string) => `${/^[aeiou]/i.test(s) ? "an" : "a"} ${low(s)}`;

export function LinkForm({
  editing,
  link,
  isNew,
  pending,
  error,
  onSave,
  onRemove,
  onCancel,
}: {
  editing: Editing;
  link: MapLink;
  isNew: boolean;
  pending: boolean;
  error: unknown;
  onSave: (x: MapLink) => void;
  onRemove: () => void;
  onCancel: () => void;
}) {
  const [x, setX] = useState(link);
  const set = (more: Partial<MapLink>) => setX((v) => ({ ...v, ...more }));
  const of = nameOf(editing, x.of);
  const to = x.to ? nameOf(editing, x.to) : null;
  const own = shownKinds(editing.shape).filter((k) => k.key !== x.of);
  const near = new Set(drawn(editing).map((b) => b.kind));
  const built = editing.built_in
    .map((b) => ({ key: b.kind, name: nameOf(editing, b.kind).one }))
    .sort((p, q) => p.name.localeCompare(q.name));
  const options = (list: { key: string; name: string }[]) =>
    list.map((o) => (
      <option key={o.key} value={o.key}>
        {o.name}
      </option>
    ));
  const title = x.title.trim() || to?.one || "";
  const back = x.back.trim() || of.many;
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (x.to && !pending) onSave({ ...x, title, back });
      }}
    >
      <Wrong error={error} />
      <Field label={`${of.one} belongs to, or leads to`}>
        {(id) => (
          <Select
            id={id}
            required
            disabled={!isNew}
            value={x.to}
            onChange={(e) => setX({ ...newLink(x.of, e.target.value), id: x.id, key: x.key, many: x.many })}
          >
            <option value="">Choose one</option>
            {own.length ? (
              <optgroup label="Your own">{options(own.map((k) => ({ key: k.key, name: k.title })))}</optgroup>
            ) : null}
            <optgroup label="On the picture">{options(built.filter((b) => near.has(b.key)))}</optgroup>
            <optgroup label="Everything else">{options(built.filter((b) => !near.has(b.key)))}</optgroup>
          </Select>
        )}
      </Field>
      {to ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={`On ${a(of.one)}, it is called`}>
              {(id) => (
                <Input
                  id={id}
                  maxLength={60}
                  placeholder={to.one}
                  value={x.title}
                  onChange={(e) => set({ title: e.target.value })}
                />
              )}
            </Field>
            <Field label={`On ${a(to.one)}, it is called`}>
              {(id) => (
                <Input
                  id={id}
                  maxLength={60}
                  placeholder={of.many}
                  value={x.back}
                  onChange={(e) => set({ back: e.target.value })}
                />
              )}
            </Field>
          </div>
          <p className="rounded-xl bg-muted px-3.5 py-2.5 text-[13px] text-foreground/80">
            On {a(of.one)} you see “{title}”, with the {low(to.one)}. On {a(to.one)} you see “{back}”, with all of its{" "}
            {low(of.many)}.
          </p>
          <Tick
            checked={x.required}
            onChange={(required) => set({ required })}
            label="Has to be filled in"
            hint={`Nobody can add ${a(of.one)} without it.`}
          />
          <More open={x.many || x.private}>
            <Tick
              checked={x.many}
              onChange={(many) => set({ many })}
              label="Can be more than one"
              hint={`One ${low(of.one)} can lead to several ${low(to.many)}.`}
            />
            <Tick
              checked={x.private}
              onChange={(on) => set({ private: on })}
              label="Only for the owner and admins"
              hint="Nobody else sees this link."
            />
          </More>
        </>
      ) : null}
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
          <Button type="submit" variant="primary" loading={pending} disabled={!x.to}>
            {isNew ? "Add link" : "Save"}
          </Button>
        </span>
      </div>
    </form>
  );
}
