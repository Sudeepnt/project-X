/** One candidate: what they sent, where they are in the steps, and what a person decides next. */
import { useState } from "react";
import { Facts, FormSheet, MoneyInput } from "@/components/kit";
import { Button, Field, Input, Segmented, Sheet, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime, formatMoney, sentence } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import { peoplePath } from "./links";
import { Chips, ChipsInput, Go, Note, PersonSelect, refresh, Sub, Waiting } from "./shared";
import type { Candidate, Employee, OfferAsked, Opening } from "./types";
import { day, isEmail, MAX_PAY_MINOR, OUT, shiftDay, stageWord, today } from "./words";

/** How many of the role's must-haves this person lists: a count of what they wrote, one sentence per case. */
export function mustLine(c: Candidate, o: Opening): string | null {
  const total = o.must_haves.length;
  if (!total) return null;
  const have = o.must_haves.filter((m) => c.skills.includes(m)).length;
  if (have === total) return total === 1 ? "Lists the must-have" : `Lists all ${total} must-haves`;
  if (have === 0) return total === 1 ? "Does not list the must-have" : `Lists none of the ${total} must-haves`;
  return `Lists ${have} of the ${total} must-haves`;
}

const SOURCES = ["Referral", "Job board", "Website", "Walk-in", "Agency"];

export function AddCandidate({
  bid,
  opening,
  open,
  onClose,
}: {
  bid: string;
  opening: Opening;
  open: boolean;
  onClose: () => void;
}) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [source, setSource] = useState("");
  const [has, setHas] = useState<string[]>([]);
  const [other, setOther] = useState<string[]>([]);
  const [notes, setNotes] = useState("");
  const emailBad = email.trim() !== "" && !isEmail(email);
  const add = useAction(
    () =>
      api.post<Candidate>(bpath(bid, `/people/openings/${opening.id}/candidates`), {
        name: name.trim(),
        email: email.trim(),
        ...(source.trim() ? { source: source.trim() } : {}),
        skills: [...has, ...other],
        notes: notes.trim(),
      }),
    {
      invalidate: refresh(bid),
      success: "Candidate added",
      onSuccess: () => {
        setName("");
        setEmail("");
        setSource("");
        setHas([]);
        setOther([]);
        setNotes("");
        onClose();
      },
    },
  );
  const toggle = (m: string) => setHas((h) => (h.includes(m) ? h.filter((x) => x !== m) : [...h, m]));
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a candidate"
      subtitle={`Someone who applied for ${opening.title}. They start at the first step.`}
      submit="Add candidate"
      pending={add.isPending}
      disabled={!name.trim() || !isEmail(email)}
      onSubmit={() => add.mutate()}
    >
      <Field label="Name">
        {(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />}
      </Field>
      <Field
        label="Email"
        hint="An offer, if you make one, is sent here."
        error={emailBad ? "This doesn't look like an email address." : null}
      >
        {(id) => (
          <Input
            id={id}
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            maxLength={320}
            required
          />
        )}
      </Field>
      <Field label="Where they came from" hint="Optional.">
        {(id) => (
          <>
            <Input
              id={id}
              value={source}
              onChange={(e) => setSource(e.target.value)}
              maxLength={60}
              list={`${id}-sources`}
            />
            <datalist id={`${id}-sources`}>
              {SOURCES.map((s) => (
                <option key={s} value={s} />
              ))}
            </datalist>
          </>
        )}
      </Field>
      {opening.must_haves.length ? (
        <fieldset>
          <legend className="mb-1.5 block text-[13px] font-medium text-foreground/80">
            Which must-haves do they list?
          </legend>
          <div className="flex flex-wrap gap-2">
            {opening.must_haves.map((m) => (
              <label
                key={m}
                className="inline-flex cursor-pointer items-center gap-2 rounded-full bg-muted px-3 py-1.5 text-[13px] has-[:checked]:bg-accent has-[:checked]:text-link"
              >
                <input
                  type="checkbox"
                  className="accent-primary"
                  checked={has.includes(m)}
                  onChange={() => toggle(m)}
                />
                {m}
              </label>
            ))}
          </div>
        </fieldset>
      ) : null}
      <Field label="Other skills" hint="Optional. One at a time.">
        {(id) => <ChipsInput id={id} value={other} onChange={setOther} lower max={30 - has.length} />}
      </Field>
      <Field label="Notes" hint="Optional. Notes can't be changed after adding, so write what you want to keep.">
        {(id) => <Textarea id={id} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={4000} />}
      </Field>
    </FormSheet>
  );
}

type Mode = null | "interview" | "offer" | "hire" | "out";

function Actions({
  bid,
  c,
  opening,
  team,
  onClose,
}: {
  bid: string;
  c: Candidate;
  opening: Opening;
  team: Employee[];
  onClose: () => void;
}) {
  const [mode, setMode] = useState<Mode>(null);
  const [when, setWhen] = useState("");
  const [pay, setPay] = useState<number | null>(null);
  const [start, setStart] = useState("");
  const [manager, setManager] = useState("");
  const [how, setHow] = useState<"rejected" | "withdrawn">("rejected");
  const [why, setWhy] = useState("");
  const base = bpath(bid, `/people/candidates/${c.id}`);
  const done = () => setMode(null);
  const move = useAction(
    (v: { stage: string; reason?: string; interview_at?: string | null }) => api.post<Candidate>(`${base}/move`, v),
    { invalidate: refresh(bid), success: (r) => `Moved to: ${stageWord(r.stage).toLowerCase()}`, onSuccess: done },
  );
  const offer = useAction(() => api.post<OfferAsked>(`${base}/offer`, { salary_minor: pay, start_date: start }), {
    invalidate: refresh(bid),
    success: "The offer is waiting for your yes. Nothing has been sent.",
    onSuccess: done,
  });
  const accept = useAction(() => api.post<{ employee: Employee }>(`${base}/accept`, { manager_id: manager || null }), {
    invalidate: refresh(bid),
    success: (r) => `${r.employee.name} is on your team. Their joining steps have started.`,
    onSuccess: done,
  });
  const erase = useAction(() => api.delete(base), {
    invalidate: refresh(bid),
    success: "Their details are erased",
    onSuccess: onClose,
  });
  const forget = async () => {
    const yes = await ask({
      title: `Erase ${c.name}'s details?`,
      body: "This removes their name, email, skills and notes for good. Use it when they ask you to, or when you no longer need them.",
      confirmLabel: "Erase their details",
      destructive: true,
    });
    if (yes) erase.mutate();
  };
  const open = !OUT.includes(c.stage) && c.stage !== "hired";
  const tomorrow = shiftDay(today(), 1);
  const payBad = pay != null && pay > MAX_PAY_MINOR;

  return (
    <div className="space-y-4">
      {c.stage === "hired" ? (
        <Note tone="good">
          {c.name} was taken on and is on your team.{" "}
          {opening.hired_employee_id ? (
            <Go to={`${peoplePath(bid, "team")}&person=${opening.hired_employee_id}`}>Open their page</Go>
          ) : null}
        </Note>
      ) : null}
      {c.offer_waiting && c.decision_id ? (
        <Waiting bid={bid} id={c.decision_id}>
          An offer is waiting for your yes. Nothing is sent to {c.name} until you approve it.
        </Waiting>
      ) : null}
      {c.stage === "offer" ? (
        <Note>
          The offer was emailed to {c.name}. When they say yes, take them on here. If they say no, mark them as not
          going ahead.
        </Note>
      ) : null}

      {mode === null ? (
        <div className="flex flex-wrap gap-2">
          {c.stage === "applied" ? (
            <Button variant="primary" loading={move.isPending} onClick={() => move.mutate({ stage: "screen" })}>
              Move to first look
            </Button>
          ) : null}
          {c.stage === "screen" ? (
            <Button variant="primary" onClick={() => setMode("interview")}>
              Move to interview
            </Button>
          ) : null}
          {c.stage === "interview" && !c.offer_waiting ? (
            <Button variant="primary" onClick={() => setMode("offer")}>
              Make an offer
            </Button>
          ) : null}
          {c.stage === "offer" ? (
            <Button variant="primary" onClick={() => setMode("hire")}>
              They said yes: take them on
            </Button>
          ) : null}
          {open ? <Button onClick={() => setMode("out")}>Not going ahead</Button> : null}
          <Button variant="ghost" loading={erase.isPending} onClick={forget}>
            Erase their details
          </Button>
        </div>
      ) : null}

      {mode === "interview" ? (
        <form
          className="space-y-3 rounded-xl bg-muted p-4"
          onSubmit={(e) => {
            e.preventDefault();
            move.mutate({ stage: "interview", interview_at: when ? new Date(when).toISOString() : null });
          }}
        >
          <Field
            label="When is the interview?"
            hint="Optional, in your own time zone. You can move them on without a time."
          >
            {(id) => <Input id={id} type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />}
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={done}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={move.isPending}>
              Move to interview
            </Button>
          </div>
        </form>
      ) : null}

      {mode === "offer" ? (
        <form
          className="space-y-3 rounded-xl bg-muted p-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (pay && start && !payBad) offer.mutate();
          }}
        >
          <Field label="Pay each month" error={payBad ? "That is too large to be a month's pay." : null}>
            {(id) => <MoneyInput id={id} value={pay} onChange={setPay} currency={opening.currency} required />}
          </Field>
          <Field label="First day" hint="A day still to come.">
            {(id) => (
              <Input
                id={id}
                type="date"
                min={tomorrow}
                value={start}
                onChange={(e) => setStart(e.target.value)}
                required
              />
            )}
          </Field>
          <p className="text-[13px] text-muted-foreground">
            This puts a card in your decisions. The offer is emailed to {c.name} only after you say yes there.
          </p>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={done}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              loading={offer.isPending}
              disabled={!pay || !start || start < tomorrow || payBad}
            >
              Ask to send the offer
            </Button>
          </div>
        </form>
      ) : null}

      {mode === "hire" ? (
        <form
          className="space-y-3 rounded-xl bg-muted p-4"
          onSubmit={(e) => {
            e.preventDefault();
            accept.mutate();
          }}
        >
          <Field label="Their manager" hint="Optional.">
            {(id) => (
              <PersonSelect
                id={id}
                people={team.filter((e) => e.status !== "left")}
                value={manager}
                onChange={setManager}
                empty="Nobody, or not decided"
              />
            )}
          </Field>
          <p className="text-[13px] text-muted-foreground">
            {c.name} joins the team as {opening.title} with the pay and first day from the offer. The role is marked as
            filled, and their joining steps start.
          </p>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={done}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={accept.isPending}>
              Take them on
            </Button>
          </div>
        </form>
      ) : null}

      {mode === "out" ? (
        <form
          className="space-y-3 rounded-xl bg-muted p-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (why.trim()) move.mutate({ stage: how, reason: why.trim() });
          }}
        >
          <Segmented
            value={how}
            onChange={setHow}
            options={[
              { value: "rejected", label: "We said no" },
              { value: "withdrawn", label: "They pulled out" },
            ]}
          />
          <Field
            label="Why"
            hint="Kept with the role so the next search can learn from it. We do not email the candidate."
          >
            {(id) => <Input id={id} value={why} onChange={(e) => setWhy(e.target.value)} maxLength={200} required />}
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={done}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={move.isPending} disabled={!why.trim()}>
              Mark as not going ahead
            </Button>
          </div>
        </form>
      ) : null}
    </div>
  );
}

export function CandidateSheet({
  bid,
  candidate: c,
  opening,
  team,
  onClose,
}: {
  bid: string;
  candidate: Candidate | undefined;
  opening: Opening;
  team: Employee[];
  onClose: () => void;
}) {
  const listed = c ? opening.must_haves.filter((m) => c.skills.includes(m)) : [];
  const missing = c ? opening.must_haves.filter((m) => !c.skills.includes(m)) : [];
  const extra = c ? c.skills.filter((s) => !opening.must_haves.includes(s)) : [];
  return (
    <Sheet
      open={!!c}
      onOpenChange={(o) => !o && onClose()}
      title={c?.name ?? "Candidate"}
      subtitle={c ? `For ${opening.title}` : undefined}
    >
      {c ? (
        <div className="space-y-6">
          <Facts
            rows={[
              ["Step", stageWord(c.stage)],
              ["At this step since", formatDateTime(c.stage_changed_at)],
              ["Email", c.email],
              ["Came from", sentence(c.source)],
              ["Added on", c.created_at ? day(c.created_at) : null],
              ["Interview", c.interview_at ? formatDateTime(c.interview_at) : null],
              [
                "Offer",
                c.offer_salary_minor != null
                  ? `${formatMoney(c.offer_salary_minor, opening.currency)} a month, starting ${day(c.offer_start_date)}`
                  : null,
              ],
              ["Why not going ahead", OUT.includes(c.stage) ? c.reason : null],
            ]}
          />
          <Actions key={`${c.id}-${c.stage}`} bid={bid} c={c} opening={opening} team={team} onClose={onClose} />
          {opening.must_haves.length ? (
            <section>
              <Sub>Must-haves for this role</Sub>
              <p className="mb-2 text-[13px] text-muted-foreground">
                {mustLine(c, opening)}. This is only a count of what they wrote; the decision is yours.
              </p>
              {listed.length ? (
                <p className="mb-1.5 text-[13px]">
                  <span className="text-muted-foreground">Listed: </span>
                  <Chips items={listed} tone="good" />
                </p>
              ) : null}
              {missing.length ? (
                <p className="text-[13px]">
                  <span className="text-muted-foreground">Not listed: </span>
                  <Chips items={missing} />
                </p>
              ) : null}
            </section>
          ) : null}
          {extra.length ? (
            <section>
              <Sub>Other skills</Sub>
              <Chips items={extra} />
            </section>
          ) : null}
          <section>
            <Sub>Notes</Sub>
            <p className="text-sm whitespace-pre-wrap text-foreground/80">{c.notes || "No notes."}</p>
          </section>
        </div>
      ) : null}
    </Sheet>
  );
}
