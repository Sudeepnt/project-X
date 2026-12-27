/** Changing what was agreed for one skill: how it works, its limits, and who is asked. */
import { useState } from "react";
import { FormSheet, MoneyInput } from "@/components/kit";
import { Field, Input, Select, Switch } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatMoney } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import { useMembers, useWords } from "./parts";
import type { AgreedSkill, Agreement, Asks } from "./types";
import { MODES, whoWord } from "./words";

/** The limits of one skill, in sentences. */
export function limitText(s: AgreedSkill, currency: string | undefined) {
  return (
    <p>
      {s.limit_minor == null
        ? "No money limit of its own."
        : `Always asks above ${formatMoney(s.limit_minor, currency)}.`}
      {s.new_customer_asks ? " Asks before writing to someone who has never paid you." : ""}
    </p>
  );
}

const START: Omit<Asks, "then"> = {
  first: "founder",
  first_assignee_id: null,
  then_assignee_id: null,
  after_hours: 24,
};

export function ChangeSheet({
  bid,
  skill,
  agreement,
  onClose,
}: {
  bid: string;
  skill: AgreedSkill;
  agreement: Agreement;
  onClose: () => void;
}) {
  const words = useWords(bid);
  const { members } = useMembers(bid);
  const currency = agreement.currency ?? "USD";
  const asks: Omit<Asks, "then"> & { then?: string | null } = { ...START, ...skill.asks };
  const [mode, setMode] = useState(skill.mode === "off" ? "shadow" : skill.mode);
  const [limit, setLimit] = useState<number | null>(skill.limit_minor ?? null);
  const [limits, setLimits] = useState<Record<string, number>>(skill.limits ?? {});
  const [newAsks, setNewAsks] = useState(skill.new_customer_asks ?? true);
  const [first, setFirst] = useState(asks.first);
  const [firstWho, setFirstWho] = useState(asks.first_assignee_id ?? "");
  const [then, setThen] = useState(asks.then ?? "");
  const [thenWho, setThenWho] = useState(asks.then_assignee_id ?? "");
  const [hours, setHours] = useState(String(asks.after_hours));
  const save = useAction(
    () =>
      api.patch(bpath(bid, `/activation/packs/${encodeURIComponent(skill.pack)}`), {
        mode,
        limit_minor: limit,
        limits,
        new_customer_asks: newAsks,
        first,
        ...(first === "team" ? { first_assignee_id: firstWho } : {}),
        ...(then ? { then, after_hours: Number(hours) } : {}),
        ...(then === "team" ? { then_assignee_id: thenWho } : {}),
      }),
    {
      invalidate: [bpath(bid, "/activation"), bpath(bid, "/twin")],
      success: "Saved. The AI follows this from now on.",
      onSuccess: onClose,
    },
  );
  const h = Number(hours);
  const bad =
    (first === "team" && !firstWho) ||
    (then === "team" && !thenWho) ||
    (!!then && !(Number.isInteger(h) && h >= 1 && h <= 720));
  const person = (id: string, value: string, set: (v: string) => void) => (
    <Select id={id} required value={value} onChange={(e) => set(e.target.value)}>
      <option value="">Pick a person</option>
      {members.map((m) => (
        <option key={m.user_id} value={m.user_id}>
          {m.name}
        </option>
      ))}
    </Select>
  );
  const live = mode !== "off";
  return (
    <FormSheet
      open
      onClose={onClose}
      title={skill.title}
      subtitle="What the AI may do with this work"
      submit="Save"
      pending={save.isPending}
      disabled={live && bad}
      onSubmit={() => save.mutate()}
    >
      <fieldset className="space-y-2">
        <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">How it works</legend>
        {MODES.map((m) => (
          <label
            key={m.value}
            className={cn(
              "flex cursor-pointer items-start gap-3 rounded-xl px-3.5 py-2.5 ring-1",
              mode === m.value ? "bg-accent ring-ring" : "ring-border hover:bg-muted",
            )}
          >
            <input
              type="radio"
              name="mode"
              className="mt-1 size-4 accent-primary"
              checked={mode === m.value}
              onChange={() => setMode(m.value)}
            />
            <span>
              <span className="block text-sm font-medium">{m.label}</span>
              <span className="block text-[13px] text-foreground/80">{m.hint}</span>
            </span>
          </label>
        ))}
        {skill.earned_by_exception === false && mode !== "exception" ? (
          <p className="text-[13px] text-muted-foreground">
            It has not earned working alone yet. You will be asked when it has.
          </p>
        ) : null}
      </fieldset>
      {live ? (
        <>
          <Field label="Always asks above" hint="Leave it empty for no money limit of its own.">
            {(id) => (
              <MoneyInput id={id} value={limit} onChange={setLimit} currency={currency} placeholder="No limit" />
            )}
          </Field>
          {skill.actions.length > 1 ? (
            <details>
              <summary className="cursor-pointer text-sm font-medium text-link">
                Other limits for single kinds of work
              </summary>
              <div className="mt-3 space-y-3">
                {skill.actions.map((a) => (
                  <Field key={a} label={words.action(a)}>
                    {(id) => (
                      <MoneyInput
                        id={id}
                        value={limits[a] ?? null}
                        currency={currency}
                        placeholder="The same as above"
                        onChange={(v) => {
                          const { [a]: _, ...rest } = limits;
                          setLimits(v === null ? rest : { ...rest, [a]: v });
                        }}
                      />
                    )}
                  </Field>
                ))}
              </div>
            </details>
          ) : null}
          <div className="flex items-center justify-between gap-4">
            <span className="text-sm">Ask before writing to someone who has never paid you</span>
            <Switch
              checked={newAsks}
              onCheckedChange={setNewAsks}
              label="Ask before writing to someone who has never paid you"
            />
          </div>
          <Field label="Who is asked first">
            {(id) => (
              <Select id={id} value={first} onChange={(e) => setFirst(e.target.value)}>
                {["founder", "team", "projectx"].map((w) => (
                  <option key={w} value={w}>
                    {whoWord(w)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {first === "team" ? (
            <Field label="Who on your team">{(id) => person(id, firstWho, setFirstWho)}</Field>
          ) : null}
          <Field label="If there is no answer, ask">
            {(id) => (
              <Select id={id} value={then} onChange={(e) => setThen(e.target.value)}>
                {asks.then ? null : <option value="">Nobody else, it waits</option>}
                {["founder", "team", "projectx"].map((w) => (
                  <option key={w} value={w}>
                    {whoWord(w)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {then === "team" ? <Field label="Who takes over">{(id) => person(id, thenWho, setThenWho)}</Field> : null}
          {then ? (
            <Field label="After how many hours" hint="From 1 to 720 (30 days).">
              {(id) => (
                <Input
                  id={id}
                  type="number"
                  min={1}
                  max={720}
                  value={hours}
                  onChange={(e) => setHours(e.target.value)}
                />
              )}
            </Field>
          ) : null}
        </>
      ) : null}
    </FormSheet>
  );
}
