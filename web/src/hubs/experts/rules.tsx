/** When a licensed person must sign before something goes ahead, and when something is sent to one by itself. */
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { Button, EmptyState, Field, Select, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { formatPercent } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { useCurrency } from "./parts";
import type { AiAction, ExpertSettings } from "./types";
import { actionWord, kindWord } from "./words";

type Change = Partial<Pick<ExpertSettings, "require" | "amount_over_minor" | "confidence_below">>;

export function RulesTab({ bid }: { bid: string }) {
  const settings = useApi<ExpertSettings>(bpath(bid, "/desk/settings"));
  const actions = useApi<AiAction[]>(bpath(bid, "/autonomy"));
  const save = useAction(
    (c: Change) => {
      const s = settings.data;
      return api.put(bpath(bid, "/desk/settings"), {
        require: s?.require ?? {},
        amount_over_minor: s?.amount_over_minor ?? null,
        confidence_below: s?.confidence_below ?? null,
        ...c,
      });
    },
    { invalidate: [bpath(bid, "/desk/settings")], success: "Saved" },
  );
  return (
    <Loaded query={settings}>
      {(s) => (
        <>
          <MustSign s={s} actions={actions.data ?? []} busy={save.isPending} save={save.mutateAsync} />
          <ByItself bid={bid} s={s} busy={save.isPending} save={save.mutate} />
        </>
      )}
    </Loaded>
  );
}

function MustSign({
  s,
  actions,
  busy,
  save,
}: {
  s: ExpertSettings;
  actions: AiAction[];
  busy: boolean;
  save: (c: Change) => Promise<unknown>;
}) {
  const [adding, setAdding] = useState(false);
  const title = (key: string) => actions.find((a) => a.action_type === key)?.title ?? actionWord(key);
  const rules = Object.entries(s.require);
  const ideas = Object.entries(s.suggested).filter(([k]) => !(k in s.require));
  const add = (
    <Button onClick={() => setAdding(true)} icon={<Plus className="size-4" aria-hidden />}>
      Add a rule
    </Button>
  );
  return (
    <Section
      title="Always needs an expert's signature"
      subtitle="Until they have signed, you can't approve it by mistake."
      flush
      action={rules.length ? add : null}
    >
      {rules.length ? (
        <ul className="divide-y divide-border border-t border-border">
          {rules.map(([action, kind]) => (
            <li key={action} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3">
              <span className="min-w-0">
                <span className="block text-sm font-medium">{title(action)}</span>
                <span className="block text-[13px] text-foreground/80">Signed by: {kindWord(kind)}</span>
              </span>
              <Button
                size="sm"
                variant="ghost"
                aria-label={`Remove the rule for ${title(action)}`}
                disabled={busy}
                onClick={() => {
                  const next = { ...s.require };
                  delete next[action];
                  void save({ require: next }).catch(() => undefined);
                }}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState
          title="No rules yet"
          body="Choose what must be read and signed by a licensed person before you can say yes to it."
          action={add}
        />
      )}
      {ideas.length ? (
        <div className="border-t border-border px-5 py-4">
          <p className="mb-2 text-[13px] text-foreground/80">Businesses often choose these:</p>
          <div className="flex flex-wrap gap-2">
            {ideas.map(([action, kind]) => (
              <Button
                key={action}
                size="sm"
                className="h-auto min-h-8 py-1.5 text-start whitespace-normal"
                disabled={busy}
                icon={<Plus className="size-4 shrink-0" aria-hidden />}
                onClick={() => void save({ require: { ...s.require, [action]: kind } }).catch(() => undefined)}
              >
                {title(action)}: {kindWord(kind)}
              </Button>
            ))}
          </div>
        </div>
      ) : null}
      {adding ? <RuleSheet s={s} actions={actions} busy={busy} save={save} onClose={() => setAdding(false)} /> : null}
    </Section>
  );
}

function RuleSheet({
  s,
  actions,
  busy,
  save,
  onClose,
}: {
  s: ExpertSettings;
  actions: AiAction[];
  busy: boolean;
  save: (c: Change) => Promise<unknown>;
  onClose: () => void;
}) {
  const free = actions.filter((a) => !(a.action_type in s.require) && a.max_level !== "never");
  const [action, setAction] = useState("");
  const [kind, setKind] = useState(s.kinds[0] ?? "accounting");
  const picked = free.find((a) => a.action_type === action);
  return (
    <FormSheet
      open
      onClose={onClose}
      title="A signature before it goes ahead"
      submit="Add the rule"
      pending={busy}
      disabled={!picked}
      onSubmit={() =>
        void save({ require: { ...s.require, [action]: kind } })
          .then(onClose)
          .catch(() => undefined)
      }
    >
      <Field label="Before this happens" hint={picked?.description}>
        {(id) => (
          <Select
            id={id}
            value={action}
            onChange={(e) => {
              setAction(e.target.value);
              const known = s.suggested[e.target.value];
              if (known) setKind(known);
            }}
          >
            <option value="">Choose what</option>
            {free.map((a) => (
              <option key={a.action_type} value={a.action_type}>
                {a.title}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Who must sign it?">
        {(id) => (
          <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
            {s.kinds.map((k) => (
              <option key={k} value={k}>
                {kindWord(k)}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </FormSheet>
  );
}

const SURE = [0.5, 0.6, 0.7, 0.8, 0.9];

function ByItself({
  bid,
  s,
  busy,
  save,
}: {
  bid: string;
  s: ExpertSettings;
  busy: boolean;
  save: (c: Change) => void;
}) {
  const currency = useCurrency(bid);
  const [amount, setAmount] = useState(s.amount_over_minor);
  const [sure, setSure] = useState(s.confidence_below);
  useEffect(() => {
    setAmount(s.amount_over_minor);
    setSure(s.confidence_below);
  }, [s.amount_over_minor, s.confidence_below]);
  const levels = sure != null && !SURE.includes(sure) ? [...SURE, sure].sort() : SURE;
  const changed = amount !== s.amount_over_minor || sure !== s.confidence_below;
  return (
    <Section
      title="Sent to an expert by itself"
      subtitle="Something waiting for your yes is sent to the right expert first when it crosses one of these lines."
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          save({ amount_over_minor: amount, confidence_below: sure });
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="When the amount is above" hint="Leave it empty to switch this off.">
            {(id) =>
              currency ? (
                <MoneyInput id={id} currency={currency} value={amount} onChange={setAmount} placeholder="Off" />
              ) : (
                <Skeleton className="h-10" />
              )
            }
          </Field>
          <Field label="When your AI is unsure" hint="How sure it says it is about its own estimate.">
            {(id) => (
              <Select
                id={id}
                value={sure ?? ""}
                onChange={(e) => setSure(e.target.value ? Number(e.target.value) : null)}
              >
                <option value="">Off</option>
                {levels.map((l) => (
                  <option key={l} value={l}>
                    Less than {formatPercent(l, 0)} sure
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Button type="submit" variant="primary" loading={busy} disabled={!changed}>
          Save
        </Button>
      </form>
    </Section>
  );
}
