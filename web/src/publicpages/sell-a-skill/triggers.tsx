/** When a skill acts and what it suggests then. */
import { Plus, Trash2 } from "lucide-react";
import { useMemo } from "react";
import { Section } from "@/components/kit";
import { Button, Field, Input, Select } from "@/components/ui";
import type { Kit, Trigger } from "./types";
import { area, plain, spaced } from "./words";

/** The departments an event or an action belongs to, in the server's order; anything else goes last. */
function grouped<T>(kit: Kit, entries: [string, T][], of: (key: string, v: T) => string) {
  const known = kit.departments.map((d) => ({ title: d.title, items: entries.filter(([k, v]) => of(k, v) === d.key) }));
  const rest = entries.filter(([k, v]) => !kit.departments.some((d) => d.key === of(k, v)));
  return [...known, { title: "Everything else", items: rest }].filter((g) => g.items.length);
}

export function EventSelect({
  id,
  kit,
  value,
  onChange,
}: {
  id: string;
  kit: Kit;
  value: string;
  onChange: (event: string) => void;
}) {
  const groups = useMemo(() => grouped(kit, Object.entries(kit.events), area), [kit]);
  return (
    <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Choose what happens</option>
      {groups.map((g) => (
        <optgroup key={g.title} label={g.title}>
          {g.items.map(([key, e]) => (
            <option key={key} value={key}>
              {plain(e.description)}
            </option>
          ))}
        </optgroup>
      ))}
    </Select>
  );
}

export function Triggers({
  kit,
  triggers,
  onChange,
}: {
  kit: Kit;
  triggers: Trigger[];
  onChange: (t: Trigger[]) => void;
}) {
  const actions = useMemo(() => grouped(kit, Object.entries(kit.actions), (_, a) => area(a.module)), [kit]);
  const put = (i: number, t: Trigger) => onChange(triggers.map((x, n) => (n === i ? t : x)));
  return (
    <Section
      title="When it acts"
      subtitle="When this happens, it suggests that. We write a test for each one, with made-up details."
      action={
        <Button
          size="sm"
          icon={<Plus className="size-4" aria-hidden />}
          onClick={() => onChange([...triggers, { event: "", where: {}, propose: { action: "", title: "" } }])}
        >
          Add one
        </Button>
      }
    >
      {triggers.length ? (
        <ul className="space-y-4">
          {triggers.map((t, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: every field is held above, so a row carries nothing of its own
            <li key={i} className="rounded-xl bg-muted p-4">
              <One
                kit={kit}
                actions={actions}
                t={t}
                n={i + 1}
                onChange={(x) => put(i, x)}
                onRemove={() => onChange(triggers.filter((_, n) => n !== i))}
              />
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">
          Nothing yet. A skill needs at least one of these, or, for one country, dates for the calendar.
        </p>
      )}
    </Section>
  );
}

function One({
  kit,
  actions,
  t,
  n,
  onChange,
  onRemove,
}: {
  kit: Kit;
  actions: { title: string; items: [string, Kit["actions"][string]][] }[];
  t: Trigger;
  n: number;
  onChange: (t: Trigger) => void;
  onRemove: () => void;
}) {
  const fields = kit.events[t.event]?.fields ?? [];
  const [only, is] = Object.entries(t.where ?? {})[0] ?? ["", ""];
  const more = Object.entries(t.where ?? {}).slice(1);
  const where = (k: string, v: string) => ({ ...(k ? { [k]: v } : {}), ...Object.fromEntries(more) });
  const say = (part: Partial<Trigger["propose"]>) => onChange({ ...t, propose: { ...t.propose, ...part } });
  return (
    <fieldset className="space-y-3" aria-label={`Number ${n}`}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-[13px] font-semibold text-foreground/80">Number {n}</span>
        <Button
          size="sm"
          variant="ghost"
          aria-label={`Take out number ${n}`}
          icon={<Trash2 className="size-4" aria-hidden />}
          onClick={onRemove}
        >
          Take out
        </Button>
      </div>
      <Field label="When this happens">
        {(id) => (
          <EventSelect id={id} kit={kit} value={t.event} onChange={(event) => onChange({ ...t, event, where: {} })} />
        )}
      </Field>
      {fields.length ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Only when" hint="Optional.">
            {(id) => (
              <Select id={id} value={only} onChange={(e) => onChange({ ...t, where: where(e.target.value, is) })}>
                <option value="">Always</option>
                {fields.map((f) => (
                  <option key={f} value={f}>
                    {spaced(f)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {only ? (
            <Field label={`${spaced(only)} is exactly`}>
              {(id) => (
                <Input
                  id={id}
                  maxLength={200}
                  value={is}
                  onChange={(e) => onChange({ ...t, where: where(only, e.target.value) })}
                />
              )}
            </Field>
          ) : null}
        </div>
      ) : null}
      <Field label="It suggests">
        {(id) => (
          <Select id={id} value={t.propose.action} onChange={(e) => say({ action: e.target.value })}>
            <option value="">Choose an action</option>
            {actions.map((g) => (
              <optgroup key={g.title} label={g.title}>
                {g.items.map(([key, a]) => (
                  <option key={key} value={key}>
                    {a.title}
                  </option>
                ))}
              </optgroup>
            ))}
          </Select>
        )}
      </Field>
      <Field label="In these words" hint="The owner reads this and says yes or no.">
        {(id) => (
          <Input id={id} maxLength={200} value={t.propose.title} onChange={(e) => say({ title: e.target.value })} />
        )}
      </Field>
      {fields.length ? (
        <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
          Put in a detail:
          {fields.map((f) => (
            <Button
              key={f}
              size="sm"
              variant="secondary"
              onClick={() => say({ title: `${t.propose.title.trimEnd()} {${f}}`.trimStart() })}
            >
              {spaced(f)}
            </Button>
          ))}
        </div>
      ) : null}
      <Field label="Why now" hint="Optional. One line the owner sees under it.">
        {(id) => (
          <Input
            id={id}
            maxLength={300}
            value={t.propose.why_now ?? ""}
            onChange={(e) => say({ why_now: e.target.value })}
          />
        )}
      </Field>
    </fieldset>
  );
}
