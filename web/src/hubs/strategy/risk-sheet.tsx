/** One risk: how likely, how bad, what is being done, who looks after it, and where it stands. */
import { useState } from "react";
import { Facts, FormSheet } from "@/components/kit";
import { Button, Field, Input, Select, Sheet, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import { Go, Pill, partPath, touched } from "./parts";
import type { Member, Risk } from "./types";
import { BAD, LIKELY, PART_KEYS, partName, riskWord, severityWord } from "./words";

interface Draft {
  title: string;
  module: string;
  likelihood: number;
  impact: number;
  mitigation: string;
  owner_user_id: string;
}

function RiskFields({
  draft,
  set,
  members,
  ownWords,
}: {
  draft: Draft;
  set: (patch: Partial<Draft>) => void;
  members: Member[];
  /** Written by a person: the words and the part of the business can be changed. */
  ownWords: boolean;
}) {
  // A part of the business that is newer than this screen keeps its place in the list.
  const parts = PART_KEYS.includes(draft.module) || !draft.module ? PART_KEYS : [...PART_KEYS, draft.module];
  return (
    <>
      {ownWords ? (
        <>
          <Field label="What could go wrong?">
            {(id) => (
              <Input
                id={id}
                maxLength={300}
                placeholder="Our biggest customer leaves"
                value={draft.title}
                onChange={(e) => set({ title: e.target.value })}
              />
            )}
          </Field>
          <Field label="Which part of the business?">
            {(id) => (
              <Select id={id} value={draft.module} onChange={(e) => set({ module: e.target.value })}>
                <option value="">All of it, or not sure</option>
                {parts.map((k) => (
                  <option key={k} value={k}>
                    {partName(k)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </>
      ) : null}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="How likely is it?">
          {(id) => (
            <Select id={id} value={draft.likelihood} onChange={(e) => set({ likelihood: Number(e.target.value) })}>
              {LIKELY.map((w, i) => (
                <option key={w} value={i + 1}>{`${i + 1}. ${w}`}</option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="How bad would it be?">
          {(id) => (
            <Select id={id} value={draft.impact} onChange={(e) => set({ impact: Number(e.target.value) })}>
              {BAD.map((w, i) => (
                <option key={w} value={i + 1}>{`${i + 1}. ${w}`}</option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <Field label="What are you doing about it?" hint="Leave it empty if nothing yet.">
        {(id) => (
          <Textarea
            id={id}
            maxLength={1000}
            value={draft.mitigation}
            onChange={(e) => set({ mitigation: e.target.value })}
          />
        )}
      </Field>
      <Field label="Who looks after it?">
        {(id) => (
          <Select id={id} value={draft.owner_user_id} onChange={(e) => set({ owner_user_id: e.target.value })}>
            <option value="">Nobody yet</option>
            {members.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name || m.email}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </>
  );
}

export function NewRisk({ bid, members, onClose }: { bid: string; members: Member[]; onClose: () => void }) {
  const [draft, setDraft] = useState<Draft>({
    title: "",
    module: "",
    likelihood: 3,
    impact: 3,
    mitigation: "",
    owner_user_id: "",
  });
  const add = useAction(
    () =>
      api.post(bpath(bid, "/strategy/risks"), {
        ...draft,
        title: draft.title.trim(),
        mitigation: draft.mitigation.trim(),
        owner_user_id: draft.owner_user_id || null,
      }),
    { invalidate: touched(bid), success: "On your list", onSuccess: onClose },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Write down a risk"
      subtitle="Naming it is half the work. You can change everything later."
      submit="Add to the list"
      pending={add.isPending}
      disabled={!draft.title.trim()}
      onSubmit={() => add.mutate()}
    >
      <RiskFields draft={draft} set={(p) => setDraft((d) => ({ ...d, ...p }))} members={members} ownWords />
    </FormSheet>
  );
}

export function RiskSheet({
  bid,
  risk,
  members,
  onClose,
}: {
  bid: string;
  risk: Risk;
  members: Member[];
  onClose: () => void;
}) {
  const start: Draft = {
    title: risk.title,
    module: risk.module,
    likelihood: risk.likelihood,
    impact: risk.impact,
    mitigation: risk.mitigation,
    owner_user_id: risk.owner_user_id ?? "",
  };
  const [draft, setDraft] = useState(start);
  const [living, setLiving] = useState(false);
  const [days, setDays] = useState("90");
  const url = bpath(bid, `/strategy/risks/${risk.id}`);
  const save = useAction(
    () => {
      const { title, module, owner_user_id, ...rest } = draft;
      return api.patch(url, {
        ...rest,
        owner_user_id: owner_user_id || null,
        ...(risk.source === "found" ? {} : { title: title.trim(), module }),
      });
    },
    { invalidate: touched(bid), success: "Saved" },
  );
  const move = useAction((body: Record<string, unknown>) => api.patch(url, body), {
    invalidate: touched(bid),
    success: (r) => {
      const now = riskWord(r as Risk).label;
      return `Now: ${now}`;
    },
    onSuccess: () => setLiving(false),
  });
  const changed = (Object.keys(start) as (keyof Draft)[]).some((k) => draft[k] !== start[k]);
  const wait = /^\d+$/.test(days) ? Number(days) : 0;
  const closed = risk.status === "closed";
  const close = async () => {
    const why = await ask({
      title: "Close this one?",
      body: "It leaves the list. You can open it again later.",
      confirmLabel: "Close it",
      input: { label: "Why? (you can leave this empty)", placeholder: "We found a second supplier" },
    });
    if (why !== null) move.mutate({ status: "closed", ...(why ? { reason: why } : {}) });
  };
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={risk.title}
      subtitle={risk.source === "found" ? "Found by the checks that run across the business" : "Written down by you"}
    >
      <div className="flex flex-wrap items-center gap-2">
        <Pill word={riskWord(risk)} />
        <Pill word={severityWord(risk.severity)} />
        <span className="text-[13px] text-muted-foreground">
          {risk.score} of 25: how likely ({risk.likelihood}) times how bad ({risk.impact})
        </span>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {closed ? null : (
          <>
            {risk.status === "mitigating" ? null : (
              <Button size="sm" loading={move.isPending} onClick={() => move.mutate({ status: "mitigating" })}>
                We're working on it
              </Button>
            )}
            <Button size="sm" aria-expanded={living} onClick={() => setLiving(!living)}>
              Live with it for now
            </Button>
          </>
        )}
        {risk.status === "open" ? null : (
          <Button size="sm" loading={move.isPending} onClick={() => move.mutate({ status: "open" })}>
            {closed ? "Open it again" : "Back to open"}
          </Button>
        )}
        {closed ? null : (
          <Button size="sm" variant="ghost" onClick={close}>
            Close it
          </Button>
        )}
      </div>
      {living ? (
        <form
          className="mt-3 flex flex-wrap items-end gap-3 rounded-xl bg-muted p-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (wait >= 1 && wait <= 365) move.mutate({ status: "accepted", review_days: wait });
          }}
        >
          <Field
            label="Look at it again in how many days?"
            hint="Then it comes back to this list by itself."
            className="min-w-0 flex-1"
          >
            {(id) => (
              <Input
                id={id}
                inputMode="numeric"
                className="max-w-28 tabular"
                value={days}
                onChange={(e) => setDays(e.target.value.replace(/\D/g, "").slice(0, 3))}
              />
            )}
          </Field>
          <Button type="submit" variant="primary" disabled={wait < 1 || wait > 365} loading={move.isPending}>
            Live with it until then
          </Button>
        </form>
      ) : null}
      <form
        className="mt-6 space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (changed && draft.title.trim()) save.mutate();
        }}
      >
        <RiskFields
          draft={draft}
          set={(p) => setDraft((d) => ({ ...d, ...p }))}
          members={members}
          ownWords={risk.source !== "found"}
        />
        <div className="flex justify-end">
          <Button type="submit" variant="primary" disabled={!changed || !draft.title.trim()} loading={save.isPending}>
            Save changes
          </Button>
        </div>
      </form>
      <div className="mt-6">
        <Facts
          rows={[
            ["Part of the business", <Part key="part" bid={bid} module={risk.module} />],
            ["First seen", formatDay(risk.first_seen)],
            ["Last seen", risk.source === "found" ? formatDay(risk.last_seen) : null],
            ["Look again on", risk.review_by ? formatDay(risk.review_by) : null],
            ["Closed on", risk.closed_at ? formatDay(risk.closed_at) : null],
            ["Why it was closed", closedWhy(risk.closed_reason)],
          ]}
        />
      </div>
    </Sheet>
  );
}

function closedWhy(reason: string): string {
  if (reason === "no longer detected") return "The checks don't see it any more";
  if (reason === "closed by a person") return "";
  return reason;
}

function Part({ bid, module }: { bid: string; module: string }) {
  const home = module ? partPath(bid, module) : null;
  return home ? <Go to={home}>{partName(module)}</Go> : partName(module) || "All of it";
}
