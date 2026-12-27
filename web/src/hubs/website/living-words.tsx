/** What the living site may say: each nudge with its switch, its words, and the one button that asks for a yes. */
import { Plus, RotateCcw, Trash2 } from "lucide-react";
import { type ReactNode, useRef, useState } from "react";
import { Section } from "@/components/kit";
import { Button, Field, Input, Sheet, Switch, Textarea } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { bpath, useAction } from "@/lib/queries";
import { outcomeSay, sitePath, sitesPath, useLivePatch } from "./data";
import { Fold, Notice, Pill, WaitingNote } from "./parts";
import type { LiveState, Nudge, Outcome, Site, Wording } from "./types";
import { nudgeWord, placeholderLabel, whereWord, whoWord } from "./words";

/** A line with its fill-in parts shown as what they become, not as code. */
export function Words({ text }: { text: string }): ReactNode {
  const parts = text.split(/(\{[a-z_]+\})/g).filter(Boolean);
  return parts.map((part, i) => {
    const name = /^\{([a-z_]+)\}$/.exec(part)?.[1];
    return name ? (
      // biome-ignore lint/suspicious/noArrayIndexKey: the parts of one line never reorder
      <span key={i} className="rounded-md bg-accent px-1.5 py-0.5 text-[0.92em] text-link">
        {placeholderLabel(name).toLowerCase()}
      </span>
    ) : (
      // biome-ignore lint/suspicious/noArrayIndexKey: the parts of one line never reorder
      <span key={i}>{part}</span>
    );
  });
}

const same = (a: Wording[] | null, b: Wording[] | null) =>
  JSON.stringify((a ?? []).map((w) => [w.text, w.button])) === JSON.stringify((b ?? []).map((w) => [w.text, w.button]));

/** How often at most, one sentence per case. */
function atMost(n: Nudge): string | null {
  const v = n.at_most?.visits;
  const p = n.at_most?.pages_per_visit;
  const visits = v === 1 ? "Shown in one visit only" : v ? `Shown in at most ${v} visits` : null;
  const pages = p === 1 ? "on one page of a visit" : p ? `on at most ${p} pages of a visit` : null;
  if (visits && pages) return `${visits}, ${pages}.`;
  if (visits) return `${visits}.`;
  if (p === 1) return "Shown on one page of a visit.";
  if (p) return `Shown on at most ${p} pages of a visit.`;
  return null;
}

export function WordsSection({ bid, site, state }: { bid: string; site: Site; state: LiveState }) {
  const [editing, setEditing] = useState<string | null>(null);
  const flip = useLivePatch(bid, site.id);
  const send = useAction(() => api.post<Outcome>(sitePath(bid, site.id, "/live/publish")), {
    invalidate: [sitesPath(bid), bpath(bid, "/decisions")],
    success: (o) => outcomeSay(o, "The new words are live"),
  });
  const open = state.nudges.find((n) => n.key === editing);
  const waiting = state.pending_decision_id;
  const notLive = state.state === "not_published";
  const canSend = state.words_changed && !waiting && !notLive;
  return (
    <Section
      title="What it may say"
      subtitle="Each of these is one small thing the website does for a visitor. Switch any of them off, or put it in your own words."
      action={
        canSend ? (
          <Button variant="primary" size="sm" loading={send.isPending} onClick={() => send.mutate()}>
            Send for your yes
          </Button>
        ) : undefined
      }
      flush
    >
      <ul className="divide-y divide-border border-t border-border">
        {state.nudges.map((n) => (
          <NudgeRow
            key={n.key}
            nudge={n}
            sent={!!waiting}
            busy={flip.isPending}
            onSwitch={(on) => flip.mutate({ nudges: { [n.key]: on } })}
            onEdit={() => setEditing(n.key)}
          />
        ))}
      </ul>
      {!state.nudges.length ? <p className="px-5 py-6 text-sm text-muted-foreground">Nothing to choose yet.</p> : null}

      <div className="border-t border-border px-5 py-4">
        {waiting ? (
          <WaitingNote bid={bid} id={waiting}>
            Visitors keep seeing the words you approved before until you say yes to the new ones.
          </WaitingNote>
        ) : notLive ? (
          <Notice>
            These words are sent for the owner's yes when the living site is switched on for the first time.
          </Notice>
        ) : state.words_changed ? (
          <Notice tone="warning">
            <span className="font-medium">You changed some words. </span>
            Visitors still see the old ones. Send the new words for the owner's yes to put them on the website.
          </Notice>
        ) : null}
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" loading={send.isPending} disabled={!canSend} onClick={() => send.mutate()}>
            Send the words for your yes
          </Button>
          <span className="text-[13px] text-muted-foreground">
            {waiting
              ? "Already sent. It waits for the owner."
              : notLive
                ? "Put your website live first."
                : state.words_changed
                  ? "One request shows every line, word for word."
                  : "Every line on the website is one you approved."}
          </span>
        </div>
        <div className="mt-4">
          <Fold
            title="What every visitor is told"
            hint="The fixed lines about remembering and forgetting. They cannot be changed."
          >
            <ul className="list-disc space-y-1 ps-5 text-[13px] text-foreground/80">
              {state.always_says.map((l) => (
                <li key={l.key}>
                  <Words text={l.text} />
                </li>
              ))}
            </ul>
          </Fold>
        </div>
      </div>
      {open ? <WordsSheet bid={bid} site={site} state={state} nudge={open} onClose={() => setEditing(null)} /> : null}
    </Section>
  );
}

function NudgeRow({
  nudge: n,
  sent,
  busy,
  onSwitch,
  onEdit,
}: {
  nudge: Nudge;
  /** A request with these words is waiting for the owner. */
  sent: boolean;
  busy: boolean;
  onSwitch: (on: boolean) => void;
  onEdit: () => void;
}) {
  const draft = n.draft ?? [];
  const changed = n.has_words && !same(n.draft, n.approved);
  const often = atMost(n);
  return (
    <li className="px-5 py-4">
      <div className="flex items-start gap-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-medium">{n.title}</h3>
            <Pill word={nudgeWord(n.status, sent)} />
          </div>
          <p className="mt-0.5 text-[13px] text-foreground/80">{n.what}</p>
          <p className="mt-1 text-xs text-muted-foreground">
            {whereWord(n.where)} · {whoWord(n.who)}
          </p>
        </div>
        <Switch checked={n.on} onCheckedChange={onSwitch} disabled={busy} label={`${n.title}: on or off`} />
      </div>

      {n.has_words && draft.length ? (
        <div className="mt-3 space-y-2">
          {draft.map((w, i) => (
            <Quote key={w.id ?? i} wording={w} tag={draft.length > 1 ? `Wording ${i + 1}` : undefined} />
          ))}
          {changed && n.approved?.length ? (
            <div className="rounded-xl bg-muted px-3.5 py-2.5">
              <p className="text-xs font-medium text-foreground/80">Visitors still see</p>
              {n.approved.map((w, i) => (
                <p key={w.id ?? i} className="mt-0.5 text-[13px] text-foreground/80">
                  <Words text={w.text || w.button} />
                  {w.text && w.button ? (
                    <>
                      {" "}
                      <span className="text-muted-foreground">
                        (button: <Words text={w.button} />)
                      </span>
                    </>
                  ) : null}
                </p>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {n.fact?.say ? <p className="mt-2 text-[13px] text-muted-foreground">{n.fact.say}</p> : null}
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1">
        {n.has_words ? (
          <Button size="sm" onClick={onEdit}>
            Change the words
          </Button>
        ) : (
          <span className="text-xs text-muted-foreground">
            It moves what is already on your page. No words of its own.
          </span>
        )}
        {often ? <span className="text-xs text-muted-foreground">{often}</span> : null}
      </div>
    </li>
  );
}

function Quote({ wording, tag }: { wording: Wording; tag?: string }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl px-3.5 py-2.5 ring-1 ring-border">
      {tag ? <span className="text-xs text-muted-foreground">{tag}</span> : null}
      {wording.text ? (
        <span className="min-w-0 text-sm">
          <Words text={wording.text} />
        </span>
      ) : null}
      {wording.button ? (
        <span className="inline-block max-w-full rounded-lg bg-accent px-3 py-1 text-[13px] font-medium">
          <Words text={wording.button} />
        </span>
      ) : null}
      {!wording.text && !wording.button ? (
        <span className="text-[13px] text-muted-foreground">Nothing written yet.</span>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------------ changing the words of one nudge */

/** A box of words with buttons that drop in the parts the website fills in by itself. */
function WordsBox({
  label,
  value,
  onChange,
  max,
  placeholders,
  multiline,
  hint,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  max: number;
  placeholders: string[];
  multiline?: boolean;
  hint?: string;
}) {
  const box = useRef<HTMLInputElement & HTMLTextAreaElement>(null);
  const insert = (name: string) => {
    const el = box.current;
    const at = el?.selectionStart ?? value.length;
    const end = el?.selectionEnd ?? value.length;
    const token = `{${name}}`;
    onChange((value.slice(0, at) + token + value.slice(end)).slice(0, max));
    requestAnimationFrame(() => {
      el?.focus();
      el?.setSelectionRange(at + token.length, at + token.length);
    });
  };
  return (
    <Field label={label} hint={hint ? `${hint} ${value.length} of ${max}.` : `${value.length} of ${max}`}>
      {(id) => (
        <>
          {multiline ? (
            <Textarea
              id={id}
              ref={box}
              rows={2}
              maxLength={max}
              value={value}
              onChange={(e) => onChange(e.target.value)}
            />
          ) : (
            <Input id={id} ref={box} maxLength={max} value={value} onChange={(e) => onChange(e.target.value)} />
          )}
          {placeholders.length ? (
            <span className="flex flex-wrap items-center gap-1.5 pt-0.5">
              <span className="text-xs text-muted-foreground">Drop in:</span>
              {placeholders.map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => insert(p)}
                  className="rounded-full bg-accent px-2.5 py-1 text-xs font-medium text-link hover:brightness-95"
                >
                  {placeholderLabel(p)}
                </button>
              ))}
            </span>
          ) : null}
        </>
      )}
    </Field>
  );
}

function WordsSheet({
  bid,
  site,
  state,
  nudge: n,
  onClose,
}: {
  bid: string;
  site: Site;
  state: LiveState;
  nudge: Nudge;
  onClose: () => void;
}) {
  const [rows, setRows] = useState<Wording[]>(() =>
    (n.draft?.length ? n.draft : [{ text: "", button: "" }]).map((w) => ({ text: w.text, button: w.button })),
  );
  const [failed, setFailed] = useState<string | null>(null);
  const save = useAction(
    (lines: Wording[]) => {
      setFailed(null);
      return api.patch(sitePath(bid, site.id, "/live"), { lines: { [n.key]: lines } }).catch((e) => {
        setFailed(errorMessage(e));
        throw e;
      });
    },
    { invalidate: [sitesPath(bid)], onSuccess: onClose },
  );
  const set = (i: number, patch: Partial<Wording>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const fact = n.fact?.name;
  const missing = rows.some((r) => (n.has_line && !r.text.trim()) || (n.has_button && !n.has_line && !r.button.trim()));
  const noFact = !!fact && rows.some((r) => !r.text.includes(`{${fact}}`));
  const max = state.limits.wordings;
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={n.title}
      subtitle={`${whereWord(n.where)}. ${n.what}`}
      footer={
        <>
          <Button
            variant="ghost"
            icon={<RotateCcw className="size-4" aria-hidden />}
            disabled={save.isPending}
            onClick={() => save.mutate([])}
          >
            Put the standard words back
          </Button>
          <Button
            variant="primary"
            loading={save.isPending}
            disabled={missing || noFact}
            onClick={() => save.mutate(rows.map((r) => ({ text: r.text.trim(), button: r.button.trim() })))}
          >
            Save as a draft
          </Button>
        </>
      }
    >
      <div className="space-y-5">
        <Notice>
          Write it the way you would say it to a customer in your shop. Words that rush people, numbers and prices are
          refused when you save. Visitors see the new words only after the owner says yes.
        </Notice>
        {rows.map((r, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: a wording has no id until it is saved
          <div key={i} className="space-y-3 rounded-xl p-4 ring-1 ring-border">
            {rows.length > 1 ? (
              <div className="flex items-center justify-between">
                <p className="text-[13px] font-medium text-foreground/80">Wording {i + 1}</p>
                <Button
                  size="sm"
                  variant="ghost"
                  icon={<Trash2 className="size-3.5" aria-hidden />}
                  onClick={() => setRows(rows.filter((_, j) => j !== i))}
                >
                  Remove
                </Button>
              </div>
            ) : null}
            {n.has_line ? (
              <WordsBox
                label="The line"
                multiline
                value={r.text}
                onChange={(text) => set(i, { text })}
                max={state.limits.line}
                placeholders={n.placeholders}
                hint={
                  fact
                    ? `Keep “${placeholderLabel(fact).toLowerCase()}” in it: that part is measured, not typed.`
                    : undefined
                }
              />
            ) : null}
            {n.has_button ? (
              <WordsBox
                label="The button"
                value={r.button}
                onChange={(button) => set(i, { button })}
                max={state.limits.button}
                placeholders={n.placeholders.filter((p) => p !== fact)}
              />
            ) : null}
            <div>
              <p className="mb-1 text-xs text-muted-foreground">How it reads</p>
              <Quote wording={r} />
            </div>
          </div>
        ))}
        {rows.length < max ? (
          <div>
            <Button
              size="sm"
              icon={<Plus className="size-3.5" aria-hidden />}
              onClick={() => setRows([...rows, { text: "", button: "" }])}
            >
              Add another wording
            </Button>
            <p className="mt-1.5 text-xs text-muted-foreground">
              With more than one wording, each visitor stays on one of them, and Results shows which is followed by more
              enquiries.
            </p>
          </div>
        ) : null}
        {failed ? (
          <Notice tone="warning">
            <span className="font-medium">Not saved. </span>
            {failed}
          </Notice>
        ) : null}
      </div>
    </Sheet>
  );
}
