/** Adding or changing one own thing, and answering what an action asks. */
import { useState } from "react";
import { FormSheet } from "@/components/kit";
import { Field, Input } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { bpath, useAction, useCurrency } from "@/lib/queries";
import { type Filled, touched, useAdd, useChange } from "./data";
import { Pick, type Picked } from "./pick";
import type { Detail, OwnAction, OwnKind, OwnMap, OwnRecord, Value, Values } from "./types";
import { changed, ValueField } from "./values";

/** "a case", "an estimate". */
export const aWord = (title: string) => `${/^[aeiou]/i.test(title) ? "an" : "a"} ${title.toLowerCase()}`;

function Wrong({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="rounded-lg bg-destructive/10 px-3.5 py-2.5 text-sm text-destructive">
      {errorMessage(error)}
    </p>
  );
}

function Details({
  details,
  values,
  set,
  people,
  currency,
  required,
}: {
  details: Detail[];
  values: Values;
  set: (key: string, v: Value) => void;
  people: OwnMap["people"];
  currency: string;
  required?: boolean;
}) {
  return details.map((d) => (
    <ValueField
      key={d.key}
      detail={d}
      value={values[d.key]}
      onChange={(v) => set(d.key, v)}
      people={people}
      currency={currency}
      required={required}
    />
  ));
}

const EMPTY: Filled = { values: {}, links: {} };

/** Add one, or change `record`. `start`: what is filled in already (the client it was opened from). */
export function OwnForm({
  bid,
  kind,
  people,
  record,
  start,
  open,
  onClose,
  onDone,
}: {
  bid: string;
  kind: OwnKind;
  people: OwnMap["people"];
  record?: OwnRecord;
  start?: { values?: Values; links?: Record<string, Picked[]> };
  open: boolean;
  onClose: () => void;
  onDone?: (r: OwnRecord) => void;
}) {
  const before = record?.values ?? {};
  const [name, setName] = useState(record?.name ?? "");
  const [values, setValues] = useState<Values>({ ...before, ...start?.values });
  const held = Object.fromEntries(
    kind.links.map((x) => [
      x.link,
      start?.links?.[x.link] ?? record?.links.out.find((o) => o.link === x.link)?.items ?? [],
    ]),
  );
  const [links, setLinks] = useState<Record<string, Picked[]>>(held);
  const currency = useCurrency(bid);
  const done = (r: OwnRecord) => {
    onClose();
    onDone?.(r);
  };
  const add = useAdd(bid, kind.key, done);
  const change = useChange(bid, record?.id ?? "", done);
  const going = record ? change : add;
  const save = () => {
    const ids = (xs: Picked[]) => xs.map((x) => x.id);
    const leads: Filled["links"] = {};
    for (const x of kind.links) {
      const now = ids(links[x.link] ?? []);
      if (record && JSON.stringify(now) === JSON.stringify(ids(held[x.link] ?? []))) continue;
      leads[x.link] = x.many ? now : (now[0] ?? null);
    }
    const body = { ...EMPTY, values: changed(before, values), links: leads };
    going.mutate(record && name === record.name ? body : { ...body, name });
  };
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={record ? `Change ${record.name}` : `Add ${aWord(kind.title)}`}
      subtitle={record ? undefined : kind.what || undefined}
      submit={record ? "Save" : "Add"}
      pending={going.isPending}
      disabled={!name.trim()}
      onSubmit={save}
    >
      <Wrong error={going.error} />
      <Field label={kind.name_label}>
        {(id) => <Input id={id} required maxLength={300} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      {kind.links.map((x) => (
        <Pick
          key={x.link}
          bid={bid}
          kind={x.to}
          label={x.title}
          many={x.many}
          required={x.required}
          value={links[x.link] ?? []}
          onChange={(v) => setLinks((l) => ({ ...l, [x.link]: v }))}
        />
      ))}
      <Details
        details={kind.details}
        values={values}
        set={(k, v) => setValues((all) => ({ ...all, [k]: v }))}
        people={people}
        currency={currency}
      />
    </FormSheet>
  );
}

/** The own details of a built-in thing. */
export function DetailsForm({
  bid,
  kind,
  id,
  details,
  before,
  people,
  open,
  onClose,
}: {
  bid: string;
  kind: string;
  id: string;
  details: Detail[];
  before: Values;
  people: OwnMap["people"];
  open: boolean;
  onClose: () => void;
}) {
  const [values, setValues] = useState<Values>(before);
  const currency = useCurrency(bid);
  const save = useAction(() => api.put(bpath(bid, `/map/on/${kind}/${id}`), { values: changed(before, values) }), {
    invalidate: touched(bid),
    quiet: true,
    success: "Saved",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Your own details"
      submit="Save"
      pending={save.isPending}
      onSubmit={() => save.mutate()}
    >
      <Wrong error={save.error} />
      <Details
        details={details}
        values={values}
        set={(k, v) => setValues((all) => ({ ...all, [k]: v }))}
        people={people}
        currency={currency}
      />
    </FormSheet>
  );
}

export interface Acted {
  status: "done" | "waiting";
  decision_id: string | null;
  added: string | null;
}
/** What an own action asks before it is done. */
export function ActForm({
  bid,
  record,
  action,
  people,
  onClose,
  onDone,
}: {
  bid: string;
  record: OwnRecord;
  action: OwnAction;
  people: OwnMap["people"];
  onClose: () => void;
  onDone: (a: Acted) => void;
}) {
  const [values, setValues] = useState<Values>(
    Object.fromEntries(action.asks.map((d) => [d.key, record.values[d.key] ?? null])),
  );
  const [name, setName] = useState("");
  const [fresh, setFresh] = useState<Values>({});
  const currency = useCurrency(bid);
  const act = useAction(
    () =>
      api.post<Acted>(bpath(bid, `/map/thing/${record.id}/actions/${action.key}`), {
        values,
        new: action.adds ? { name, values: fresh } : null,
      }),
    { invalidate: [...touched(bid), bpath(bid, "/decisions"), bpath(bid, "/cockpit")], quiet: true, onSuccess: onDone },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title={action.title}
      subtitle={action.yes ? "This asks for a yes first." : action.what || undefined}
      submit={action.yes ? "Ask for a yes" : action.title}
      pending={act.isPending}
      onSubmit={() => act.mutate()}
    >
      <Wrong error={act.error} />
      <Details
        details={action.asks}
        values={values}
        set={(k, v) => setValues((all) => ({ ...all, [k]: v }))}
        people={people}
        currency={currency}
        required
      />
      {action.adds ? (
        <>
          <Field label={`${action.adds.one}: ${action.adds.name_label.toLowerCase()}`}>
            {(id) => <Input id={id} required maxLength={300} value={name} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <Details
            details={action.adds.asks}
            values={fresh}
            set={(k, v) => setFresh((all) => ({ ...all, [k]: v }))}
            people={people}
            currency={currency}
            required
          />
        </>
      ) : null}
    </FormSheet>
  );
}
