/**
 * An own action: a name, what it changes, and who may do it. It fills in details of the thing and may add a linked one.
 * It can't pay, publish, sign or write to anybody outside: those stay with the product's own actions and their rules.
 */
import { Plus, X } from "lucide-react";
import { useState } from "react";
import { Button, Field, Input, Select } from "@/components/ui";
import type { Detail, Value } from "../own/types";
import { ValueField } from "../own/values";
import { nameOf, shownDetails, shownLinks } from "./edit";
import { Tick, Wrong } from "./parts";
import type { Editing, MapAction, MapKind, SetTo } from "./types";

const HOW: [SetTo["how"], string, Detail["type"][] | null][] = [
  ["value", "becomes", null],
  ["ask", "is asked each time", null],
  ["today", "becomes that day", ["date"]],
  ["now", "becomes that moment", ["datetime"]],
  ["me", "becomes whoever does it", ["member"]],
  ["empty", "is emptied", null],
];

function Sets({
  details,
  sets,
  onChange,
  legend,
  askOnly,
}: {
  details: Detail[];
  sets: SetTo[];
  onChange: (s: SetTo[]) => void;
  legend: string;
  askOnly?: boolean;
}) {
  const left = details.filter((d) => !sets.some((s) => s.detail === d.key));
  const set = (at: number, more: Partial<SetTo>) => onChange(sets.map((s, i) => (i === at ? { ...s, ...more } : s)));
  // Who is on the team isn't known here: an action gives a thing to whoever does it, or asks.
  const fitting = (d: Detail | undefined) =>
    HOW.filter(([how, , types]) => (types ? d && types.includes(d.type) : how !== "value" || d?.type !== "member"));
  // A new one starts with what the detail is mostly for: a choice becomes something, the rest is asked.
  const start = (d: Detail): SetTo => ({
    detail: d.key,
    how: d.type === "choice" && !askOnly ? "value" : "ask",
    value: null,
  });
  return (
    <fieldset className="space-y-2">
      <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">{legend}</legend>
      {sets.map((s, i) => {
        const d = details.find((x) => x.key === s.detail);
        return (
          <div key={s.detail} className="rounded-xl bg-muted p-2.5">
            <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-1.5 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
              <Select
                aria-label="Detail"
                value={s.detail}
                onChange={(e) => {
                  const next = details.find((x) => x.key === e.target.value);
                  if (next) onChange(sets.map((x, n) => (n === i ? start(next) : x)));
                }}
              >
                {details
                  .filter((x) => x.key === s.detail || left.includes(x))
                  .map((x) => (
                    <option key={x.key} value={x.key}>
                      {x.title}
                    </option>
                  ))}
              </Select>
              <Select
                aria-label={`What happens to ${d?.title ?? "it"}`}
                className="max-sm:order-1 max-sm:col-span-2"
                value={s.how}
                onChange={(e) => set(i, { how: e.target.value as SetTo["how"], value: null })}
              >
                {fitting(d).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </Select>
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Leave ${d?.title ?? "it"} alone`}
                onClick={() => onChange(sets.filter((_, n) => n !== i))}
              >
                <X className="size-4" aria-hidden />
              </Button>
            </div>
            {s.how === "value" && d ? (
              <div className="mt-2">
                <ValueField
                  detail={{ ...d, title: `${d.title} becomes`, hint: "", required: true }}
                  value={s.value as Value}
                  onChange={(value) => set(i, { value })}
                  people={[]}
                  currency="USD"
                />
              </div>
            ) : null}
          </div>
        );
      })}
      {left.length ? (
        <Button
          variant="ghost"
          size="sm"
          icon={<Plus className="size-4" />}
          onClick={() => left[0] && onChange([...sets, start(left.find((d) => d.stands) ?? left[0])])}
        >
          {sets.length ? "And another detail" : "Choose a detail"}
        </Button>
      ) : null}
    </fieldset>
  );
}

export function ActionForm({
  editing,
  kind,
  action,
  isNew,
  pending,
  error,
  onSave,
  onRemove,
  onCancel,
}: {
  editing: Editing;
  kind: MapKind;
  action: MapAction;
  isNew: boolean;
  pending: boolean;
  error: unknown;
  onSave: (a: MapAction) => void;
  onRemove: () => void;
  onCancel: () => void;
}) {
  const [a, setA] = useState(action);
  const set = (more: Partial<MapAction>) => setA((x) => ({ ...x, ...more }));
  const details = shownDetails(editing.shape, kind.key);
  const stands = details.find((d) => d.stands);
  const into = shownLinks(editing.shape).filter((x) => x.to === kind.key);
  const adds = into.find((x) => x.key === a.adds?.link);
  const one = kind.title.toLowerCase();
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (a.title.trim() && !pending) onSave({ ...a, title: a.title.trim() });
      }}
    >
      <Wrong error={error} />
      <Field label="What does the button say?">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={60}
            autoFocus={isNew}
            placeholder={`Close the ${one}`}
            value={a.title}
            onChange={(e) => set({ title: e.target.value })}
          />
        )}
      </Field>
      {details.length ? (
        <Sets
          legend={`What changes on the ${one}?`}
          details={details}
          sets={a.sets}
          onChange={(sets) => set({ sets })}
        />
      ) : (
        <p className="rounded-xl bg-muted px-3.5 py-2.5 text-[13px] text-foreground/80">
          Give the {one} a detail first: an action fills in details.
        </p>
      )}
      {into.length ? (
        <Field label="Does it also add something?">
          {(id) => (
            <Select
              id={id}
              value={a.adds?.link ?? ""}
              onChange={(e) => set({ adds: e.target.value ? { link: e.target.value, sets: [] } : null })}
            >
              <option value="">No</option>
              {into.map((x) => (
                <option key={x.key} value={x.key}>
                  {nameOf(editing, x.of).one}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ) : null}
      {adds && a.adds ? (
        <Sets
          legend={`What is filled in on the new ${nameOf(editing, adds.of).one.toLowerCase()}?`}
          askOnly
          details={shownDetails(editing.shape, adds.of)}
          sets={a.adds.sets}
          onChange={(sets) => set({ adds: { link: adds.key, sets } })}
        />
      ) : null}
      {stands ? (
        <fieldset>
          <legend className="mb-1 text-[13px] font-medium text-foreground/80">When is the button there?</legend>
          <p className="mb-1 text-[13px] text-muted-foreground">None ticked: always.</p>
          <div className="grid gap-x-4 sm:grid-cols-2">
            {stands.choices
              .filter((c) => !c.hidden)
              .map((c) => (
                <Tick
                  key={c.key || c.title}
                  label={c.title}
                  checked={a.when.includes(c.key)}
                  onChange={(on) => set({ when: on ? [...a.when, c.key] : a.when.filter((w) => w !== c.key) })}
                />
              ))}
          </div>
        </fieldset>
      ) : null}
      <Field label="Who may do it?">
        {(id) => (
          <Select id={id} value={a.who} onChange={(e) => set({ who: e.target.value as MapAction["who"] })}>
            <option value="anyone">Anyone on the team</option>
            <option value="admin">The owner and admins</option>
            <option value="owner">Only the owner</option>
          </Select>
        )}
      </Field>
      <Tick
        checked={a.yes}
        onChange={(yes) => set({ yes })}
        label="Ask for a yes first"
        hint="It becomes a card under “Waiting for you”, and is done after somebody says yes."
      />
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
          <Button
            type="submit"
            variant="primary"
            loading={pending}
            disabled={!a.title.trim() || !(a.sets.length || a.adds)}
          >
            {isNew ? "Add action" : "Save"}
          </Button>
        </span>
      </div>
    </form>
  );
}
