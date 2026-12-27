/** What the AI may start, skill by skill: the first agreement, what is agreed now, and every change to it. */
import { useState } from "react";
import { Loaded, LoadedList, MoneyInput, Section } from "@/components/kit";
import { Button, EmptyState, Field, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatDateTime, sentence } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { MoreButton } from "./more";
import { Go, hubPath, Notice, Pill, useMembers, useWho, useWords } from "./parts";
import { ChangeSheet, limitText } from "./trial-form";
import type { AgreedSkill, Agreement, AgreementVersion, Suggested } from "./types";
import { MODES, modeWord } from "./words";

export function TrialTab({ bid }: { bid: string }) {
  const q = useApi<Agreement>(bpath(bid, "/activation"));
  return (
    <Loaded query={q} rows={6}>
      {(a) => (a.agreed ? <Agreed bid={bid} a={a} /> : <First key={a.suggestion?.length} bid={bid} a={a} />)}
    </Loaded>
  );
}

/* ------------------------------------------------------------------ the first agreement */

interface Pick extends Suggested {
  on: boolean;
}

function First({ bid, a }: { bid: string; a: Agreement }) {
  const { owner } = useWho(bid);
  const [picks, setPicks] = useState<Pick[]>(() => (a.suggestion ?? []).map((s) => ({ ...s, on: true })));
  const set = (pack: string, change: Partial<Pick>) =>
    setPicks(picks.map((p) => (p.pack === pack ? { ...p, ...change } : p)));
  const chosen = picks.filter((p) => p.on);
  const agree = useAction(
    () =>
      api.post(bpath(bid, "/activation/agree"), {
        packs: chosen.map((p) => ({
          pack: p.pack,
          mode: p.mode,
          limit_minor: p.limit_minor,
          new_customer_asks: p.new_customer_asks,
        })),
      }),
    {
      invalidate: [bpath(bid, "/activation"), bpath(bid, "/twin")],
      success: "Agreed. The AI follows this from now on.",
    },
  );
  const go = async () => {
    const yes = await ask({
      title: "Agree and start?",
      body: `Skills in use: ${chosen.length}. Every other skill is switched off, and you add them here one at a time. You can change any of them later, but not go back to having no agreement.`,
      confirmLabel: "Agree and start",
    });
    if (yes) agree.mutate();
  };
  return (
    <>
      <Notice>
        <p>Nothing is agreed yet. {a.until_then}</p>
        <p className="mt-1">
          An agreement says what the AI may start with. A good start is a trial period: it writes down what it would
          have done beside what you did, nothing goes out, and you say whether it was right.
        </p>
      </Notice>
      <Section
        title="A first agreement, ready to change"
        subtitle="Tick what the AI may work on, and how much it may do"
        flush
      >
        <ul className="divide-y divide-border border-t border-border">
          {picks.map((p) => (
            <li key={p.pack} className="grid gap-3 px-5 py-4 lg:grid-cols-[1fr_190px_170px] lg:items-start">
              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1 size-4 accent-primary"
                  checked={p.on}
                  disabled={!owner}
                  onChange={(e) => set(p.pack, { on: e.target.checked })}
                />
                <span>
                  <span className="block text-sm font-medium">{p.title}</span>
                  <span className="block text-[13px] text-muted-foreground">
                    {p.on ? p.why : "It will be switched off."}
                  </span>
                </span>
              </label>
              {p.on ? (
                <>
                  <Field label="How it works">
                    {(id) => (
                      <Select
                        id={id}
                        value={p.mode}
                        disabled={!owner}
                        onChange={(e) => set(p.pack, { mode: e.target.value })}
                      >
                        {MODES.filter((m) => m.value === "shadow" || m.value === "approve" || m.value === p.mode).map(
                          (m) => (
                            <option key={m.value} value={m.value}>
                              {m.label}
                            </option>
                          ),
                        )}
                      </Select>
                    )}
                  </Field>
                  <Field label="Always asks above">
                    {(id) => (
                      <MoneyInput
                        id={id}
                        value={p.limit_minor}
                        currency={p.currency}
                        placeholder="No limit"
                        onChange={(limit_minor) => set(p.pack, { limit_minor })}
                      />
                    )}
                  </Field>
                </>
              ) : null}
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-5 py-4">
          <p className="max-w-lg text-[13px] text-muted-foreground">
            The AI also asks before writing to someone who has never paid you. You can change that for each skill
            afterwards.
          </p>
          {owner ? (
            <Button variant="primary" loading={agree.isPending} disabled={!chosen.length} onClick={go}>
              Agree and start
            </Button>
          ) : (
            <p className="text-[13px] text-muted-foreground">Only an owner can agree this.</p>
          )}
        </div>
      </Section>
    </>
  );
}

/* ------------------------------------------------------------------ what is agreed */

function trialText(s: AgreedSkill): string | null {
  if (!s.shadow) return null;
  const until = s.shadow.until ? `On trial until ${formatDate(s.shadow.until)}.` : "On trial.";
  if (!s.shadow.drafts) return `${until} Nothing has come up for it yet.`;
  if (!s.shadow.graded) return `${until} Written so far: ${s.shadow.drafts}. You have not checked any yet.`;
  return `${until} Written so far: ${s.shadow.drafts}. Right ${s.shadow.right} of the ${s.shadow.graded} you checked.`;
}

function AgreedRow({ bid, a, s, onChange }: { bid: string; a: Agreement; s: AgreedSkill; onChange?: () => void }) {
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
      <div className="min-w-0 flex-1 basis-64">
        <Go to={hubPath(bid, s.pack)} className="text-sm font-medium hover:underline">
          {s.title}
        </Go>
        {s.mode === "off" ? null : (
          <div className="text-[13px] text-muted-foreground">
            {trialText(s) ? <p>{trialText(s)}</p> : null}
            {limitText(s, a.currency)}
            {s.mode !== "shadow" && s.clean_days !== undefined ? (
              <p>{s.clean_days === 1 ? "1 day without a mistake." : `${s.clean_days} days without a mistake.`}</p>
            ) : null}
          </div>
        )}
      </div>
      <Pill word={modeWord(s.mode)} />
      {onChange ? (
        <Button size="sm" onClick={onChange} aria-label={`Change ${s.title}`}>
          {s.mode === "off" ? "Switch on" : "Change"}
        </Button>
      ) : null}
    </li>
  );
}

function Agreed({ bid, a }: { bid: string; a: Agreement }) {
  const { owner } = useWho(bid);
  const words = useWords(bid);
  const [open, setOpen] = useState<AgreedSkill | null>(null);
  const packs = a.packs ?? [];
  const on = packs.filter((p) => p.mode !== "off");
  const off = packs.filter((p) => p.mode === "off");
  const groups = [...new Set(off.map((p) => p.department))];
  const toCheck = on.some((p) => p.shadow && p.shadow.drafts > p.shadow.graded);
  const row = (s: AgreedSkill) => (
    <AgreedRow key={s.pack} bid={bid} a={a} s={s} onChange={owner ? () => setOpen(s) : undefined} />
  );
  return (
    <>
      {toCheck ? (
        <Notice tone="warning">
          There is work from the trial for you to check.{" "}
          <Go to={`${hubPath(bid)}`} search={{ tab: "check" }}>
            Check it now
          </Go>
        </Notice>
      ) : null}
      <Section title="Working now" subtitle={a.agreed_at ? `Last changed ${formatDate(a.agreed_at)}` : undefined} flush>
        {on.length ? (
          <ul className="divide-y divide-border border-t border-border">{on.map(row)}</ul>
        ) : (
          <EmptyState title="Everything is switched off" body="Switch on a skill below to start." />
        )}
      </Section>
      {off.length ? (
        <Section
          title="Switched off"
          subtitle={`Add them one at a time: a new one can start when the last has gone ${a.clean_days_needed} days without a mistake`}
          flush
        >
          <div className="border-t border-border">
            {groups.map((g) => (
              <details key={g} className="border-b border-border last:border-b-0">
                <summary className="cursor-pointer px-5 py-3 text-sm font-medium hover:bg-muted">
                  {words.department(g)}{" "}
                  <span className="text-muted-foreground tabular">
                    ({off.filter((p) => p.department === g).length})
                  </span>
                </summary>
                <ul className="divide-y divide-border border-t border-border">
                  {off.filter((p) => p.department === g).map(row)}
                </ul>
              </details>
            ))}
          </div>
        </Section>
      ) : null}
      <Versions bid={bid} />
      {open ? <ChangeSheet bid={bid} skill={open} agreement={a} onClose={() => setOpen(null)} /> : null}
    </>
  );
}

/* ------------------------------------------------------------------ every version */

const CHANGE: Record<string, string> = {
  agreed: "Agreed the first set",
  started: "Switched on",
  stopped: "Switched off",
  tightened: "Allowed less",
  loosened: "Allowed more",
  changed: "Changed",
};

function Versions({ bid }: { bid: string }) {
  const list = useList<AgreementVersion>(bpath(bid, "/activation/versions?limit=10"));
  const words = useWords(bid);
  const { name } = useMembers(bid);
  const what = (v: AgreementVersion): string => {
    const [verb = "", keys = ""] = v.change.split(": ");
    const names = keys.split(", ").filter(Boolean).map(words.skill);
    return `${CHANGE[verb] ?? sentence(verb)}${names.length ? `: ${names.join(", ")}` : ""}`;
  };
  return (
    <Section title="Every change to the agreement" subtitle="Newest first" flush>
      <LoadedList list={list} rows={2}>
        {(rows) => (
          <>
            <ol className="divide-y divide-border border-t border-border">
              {rows.map((v) => (
                <li key={v.version} className="px-5 py-3">
                  <details>
                    <summary className="cursor-pointer text-sm">
                      <span className="font-medium break-words">{what(v)}</span>
                      <span className="block text-[13px] text-muted-foreground">
                        {name(v.agreed_by)}, {formatDateTime(v.agreed_at)}
                      </span>
                    </summary>
                    <ul className="mt-2 space-y-1.5 text-[13px]">
                      {Object.entries(v.terms)
                        .filter(([, t]) => t.mode !== "off")
                        .map(([key, t]) => (
                          <li key={key}>
                            <span className="font-medium">{words.skill(key)}</span>: {modeWord(t.mode).label}
                          </li>
                        ))}
                    </ul>
                  </details>
                </li>
              ))}
            </ol>
            <MoreButton list={list} />
          </>
        )}
      </LoadedList>
    </Section>
  );
}
