/** Making a deal, changing its facts, and the small sheets that fix one thing about it. */
import { useEffect, useState } from "react";
import { FormSheet, MoneyInput } from "@/components/kit";
import { Field, Input, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { gpath, useAction } from "@/lib/queries";
import { touched, useBoards, useLater } from "./data";
import { PersonPicker } from "./parts";
import type { Board, Deal, Overview, Person } from "./types";
import { DEAL_TYPES, dayIn, dealTypeWord, shiftDay } from "./words";

/** Change a deal. What is left out stays as it is; an empty value is cleared. */
export type DealChange = Partial<{
  title: string;
  value_minor: number;
  stage_key: string;
  lost_reason: string;
  notes: string | null;
  next_action: string | null;
  next_action_at: string | null;
  expected_close: string | null;
  contact_id: string | null;
  deal_type: string;
}>;

export function useChangeDeal(bid: string, id: string, success: string, onDone?: () => void) {
  return useAction((change: DealChange) => api.patch<Deal>(gpath(bid, `/deals/${id}`), change), {
    invalidate: touched(bid),
    success,
    onSuccess: onDone,
  });
}

/** Next steps are due at nine in the morning, on the business's own clock. */
const atNine = (day: string) => `${day}T09:00:00`;

/* ------------------------------------------------------------------ won, lost */

export function useCloseDeal(bid: string, refetch?: () => void) {
  const later = useLater(() => refetch?.());
  const close = useAction(
    ({ id, ...change }: DealChange & { id: string; done: string }) =>
      api.patch<Deal>(gpath(bid, `/deals/${id}`), { stage_key: change.stage_key, lost_reason: change.lost_reason }),
    {
      invalidate: touched(bid),
      success: (d) => (d.status === "won" ? "Well done. The deal is won." : "The deal is closed as lost."),
      onSuccess: later,
    },
  );
  const boards = useBoards(bid).data?.items;
  const stageOf = (deal: Deal, kind: string) =>
    boards?.find((b) => b.id === deal.pipeline_id)?.stages.find((s) => s.kind === kind)?.key;
  return {
    pending: close.isPending,
    won: async (deal: Deal) => {
      const stage = stageOf(deal, "won");
      if (!stage) return;
      const yes = await ask({
        title: `Is “${deal.title}” won?`,
        body: "The invoice, the job, a kick-off meeting and the customer agreement are prepared for you. Anything that reaches the customer still waits for your yes.",
        confirmLabel: "Mark as won",
      });
      if (yes) close.mutate({ id: deal.id, stage_key: stage, done: "won" });
    },
    lost: async (deal: Deal) => {
      const stage = stageOf(deal, "lost");
      if (!stage) return;
      const reason = await ask({
        title: `Close “${deal.title}” as lost?`,
        body: "Say why in a few words. Your results show the reasons that come up most.",
        confirmLabel: "Close as lost",
        input: { label: "Why was it lost?", placeholder: "Went with a cheaper supplier", required: true },
      });
      if (reason) close.mutate({ id: deal.id, stage_key: stage, lost_reason: reason.slice(0, 300), done: "lost" });
    },
  };
}

/* ------------------------------------------------------------------ fix one thing */

export type Fix = "next_step" | "close_date" | "value" | "stage";

/** Which small sheet solves each kind of problem. A kind we don't know opens the deal instead. */
export const FIX_FOR: Record<string, { fix: Fix; label: string }> = {
  no_next_step: { fix: "next_step", label: "Set the next step" },
  close_passed: { fix: "close_date", label: "Change the date" },
  no_value: { fix: "value", label: "Set its value" },
  stale: { fix: "stage", label: "Move it on" },
};

export function FixSheet({
  bid,
  deal,
  fix,
  info,
  onClose,
}: {
  bid: string;
  deal: Deal | null;
  fix: Fix | null;
  info: Overview;
  onClose: () => void;
}) {
  const [step, setStep] = useState("");
  const [day, setDay] = useState("");
  const [value, setValue] = useState<number | null>(null);
  const [stage, setStage] = useState("");
  const boards = useBoards(bid).data?.items;
  const stages = boards?.find((b) => b.id === deal?.pipeline_id)?.stages.filter((s) => s.kind === "open") ?? [];
  const save = useChangeDeal(bid, deal?.id ?? "", "Saved", onClose);
  // biome-ignore lint/correctness/useExhaustiveDependencies: fill the form once, when the sheet opens
  useEffect(() => {
    if (!deal) return;
    const tomorrow = shiftDay(info.today, 1);
    setStep(deal.next_action ?? "");
    setValue(deal.value_minor || null);
    setStage(deal.stage_key);
    const old = deal.next_action_at ? dayIn(deal.next_action_at, info.timezone) : "";
    if (fix === "close_date")
      setDay(deal.expected_close && deal.expected_close >= info.today ? deal.expected_close : "");
    else setDay(old >= info.today ? old : tomorrow);
  }, [deal?.id, fix]);
  if (!deal || !fix) return null;
  const forms = {
    next_step: {
      title: "What happens next?",
      submit: "Save the next step",
      ok: !!step.trim() && !!day,
      go: () => save.mutate({ next_action: step.trim(), next_action_at: atNine(day) }),
    },
    close_date: {
      title: "When will they decide?",
      submit: "Save the date",
      ok: !!day,
      go: () => save.mutate({ expected_close: day }),
    },
    value: {
      title: "What is it worth?",
      submit: "Save the value",
      ok: !!value,
      go: () => save.mutate({ value_minor: value ?? 0 }),
    },
    stage: {
      title: "How far is this deal?",
      submit: "Move the deal",
      ok: !!stage && stage !== deal.stage_key,
      go: () => save.mutate({ stage_key: stage }),
    },
  }[fix];
  return (
    <FormSheet
      open
      onClose={onClose}
      title={forms.title}
      subtitle={deal.customer_name ? `${deal.title}, ${deal.customer_name}` : deal.title}
      submit={forms.submit}
      pending={save.isPending}
      disabled={!forms.ok}
      onSubmit={forms.go}
    >
      {fix === "next_step" ? (
        <>
          <Field label="The next step" hint="One thing somebody has to do, such as “Send a sample box”.">
            {(id) => <Input id={id} autoFocus maxLength={300} value={step} onChange={(e) => setStep(e.target.value)} />}
          </Field>
          <Field label="By when">
            {(id) => (
              <Input
                id={id}
                type="date"
                className="w-48"
                min={info.today}
                value={day}
                onChange={(e) => setDay(e.target.value)}
              />
            )}
          </Field>
        </>
      ) : fix === "close_date" ? (
        <Field label="Expected to close on" hint="Your best guess. You can change it any time.">
          {(id) => (
            <Input
              id={id}
              type="date"
              autoFocus
              className="w-48"
              min={info.today}
              value={day}
              onChange={(e) => setDay(e.target.value)}
            />
          )}
        </Field>
      ) : fix === "value" ? (
        <Field label="Value, before tax" hint="What the customer would pay you if they say yes.">
          {(id) => <MoneyInput id={id} value={value} onChange={setValue} currency={deal.currency} />}
        </Field>
      ) : (
        <Field label="Stage" hint={`It is at “${deal.stage_label}” now. If it won't happen, close it as lost instead.`}>
          {(id) => (
            <Select id={id} value={stage} onChange={(e) => setStage(e.target.value)}>
              {stages.map((s) => (
                <option key={s.key} value={s.key}>
                  {s.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ a new deal */

export function NewDeal({
  bid,
  info,
  open,
  onClose,
  person,
  onMade,
}: {
  bid: string;
  info: Overview;
  open: boolean;
  onClose: () => void;
  /** Filled in when the deal starts from a person. */
  person?: Person | null;
  onMade: (deal: Deal) => void;
}) {
  const boards = useBoards(bid).data?.items ?? [];
  const [who, setWho] = useState<Person | null>(person ?? null);
  const [title, setTitle] = useState("");
  const [value, setValue] = useState<number | null>(null);
  const [day, setDay] = useState("");
  const [type, setType] = useState("one_time");
  const [boardId, setBoardId] = useState("");
  // biome-ignore lint/correctness/useExhaustiveDependencies: a fresh form each time the sheet opens
  useEffect(() => {
    if (!open) return;
    setWho(person ?? null);
    setTitle("");
    setValue(null);
    setDay("");
    setType("one_time");
  }, [open, person?.id]);
  const board: Board | undefined = boards.find((b) => b.id === boardId) ?? boards[0];
  const save = useAction(
    () =>
      api.post<Deal>(gpath(bid, "/deals"), {
        pipeline_id: board?.id,
        title: title.trim(),
        contact_id: who?.id,
        value_minor: value ?? 0,
        expected_close: day || undefined,
        deal_type: type,
      }),
    {
      invalidate: touched(bid),
      success: "Deal added",
      onSuccess: (d) => {
        onClose();
        onMade(d);
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="New deal"
      subtitle="Something you hope to sell to somebody."
      submit="Add the deal"
      pending={save.isPending}
      disabled={!title.trim() || !board}
      onSubmit={() => save.mutate()}
    >
      <Field label="What it is" hint="Such as “Coffee for three floors, monthly”.">
        {(id) => <Input id={id} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <PersonPicker
        bid={bid}
        value={who}
        onChange={setWho}
        hint="Pick them now so the proposal, the emails and the meetings know who it is for."
      />
      <Field label="Value, before tax" hint="A guess is fine. Leave it empty if you don't know yet.">
        {(id) => <MoneyInput id={id} value={value} onChange={setValue} currency={info.currency} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Expected to close on">
          {(id) => <Input id={id} type="date" min={info.today} value={day} onChange={(e) => setDay(e.target.value)} />}
        </Field>
        <TypeField value={type} onChange={setType} />
      </div>
      {boards.length > 1 ? (
        <Field label="Which board">
          {(id) => (
            <Select id={id} value={board?.id} onChange={(e) => setBoardId(e.target.value)}>
              {boards.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ) : null}
    </FormSheet>
  );
}

function TypeField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const known = DEAL_TYPES.some(([k]) => k === value);
  return (
    <Field label="Kind of sale">
      {(id) => (
        <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
          {known ? null : <option value={value}>{dealTypeWord(value)}</option>}
          {DEAL_TYPES.map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}

/* ------------------------------------------------------------------ change its facts */

export function EditDeal({
  bid,
  deal,
  person,
  open,
  onClose,
}: {
  bid: string;
  deal: Deal;
  person: Person | null;
  open: boolean;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(deal.title);
  const [who, setWho] = useState<Person | null>(person);
  const [value, setValue] = useState<number | null>(deal.value_minor || null);
  const [day, setDay] = useState(deal.expected_close ?? "");
  const [type, setType] = useState(deal.deal_type);
  // biome-ignore lint/correctness/useExhaustiveDependencies: start from the deal as it is each time the sheet opens
  useEffect(() => {
    if (!open) return;
    setTitle(deal.title);
    setWho(person);
    setValue(deal.value_minor || null);
    setDay(deal.expected_close ?? "");
    setType(deal.deal_type);
  }, [open]);
  const save = useChangeDeal(bid, deal.id, "Deal changed", onClose);
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Change this deal"
      submit="Save changes"
      pending={save.isPending}
      disabled={!title.trim()}
      onSubmit={() =>
        save.mutate({
          title: title.trim(),
          contact_id: who?.id ?? null,
          value_minor: value ?? 0,
          expected_close: day || null,
          deal_type: type,
        })
      }
    >
      <Field label="What it is">
        {(id) => <Input id={id} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <PersonPicker bid={bid} value={who} onChange={setWho} />
      <Field label="Value, before tax">
        {(id) => <MoneyInput id={id} value={value} onChange={setValue} currency={deal.currency} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Expected to close on">
          {(id) => <Input id={id} type="date" value={day} onChange={(e) => setDay(e.target.value)} />}
        </Field>
        <TypeField value={type} onChange={setType} />
      </div>
    </FormSheet>
  );
}
