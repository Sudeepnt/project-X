/** One skill: how the work is done, how much of it the AI may do alone, how well it went, what it was taught. */
import { useState } from "react";
import { Facts, Loaded, LoadedList, Section, Stat, Stats } from "@/components/kit";
import { Button, PageHeader } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { formatDate, formatNumber } from "@/lib/format";
import { bpath, useApi, useList } from "@/lib/queries";
import { CorrectionRow } from "./corrections";
import { StepsSection } from "./how";
import { MoreButton } from "./more";
import { BackLink, decisionPath, Go, hubPath, Pill, useWho, useWords } from "./parts";
import { ChangeSheet, limitText } from "./trial-form";
import type { ActionRow, Agreement, Correction, Skill, SkillLessons } from "./types";
import { expertWord, lessonsWord, levelWord, modeWord, stageWord, toolWord } from "./words";

function Alone({ bid, skill }: { bid: string; skill: Skill }) {
  const rows = useApi<ActionRow[]>(bpath(bid, "/autonomy"));
  const mine = (rows.data ?? []).filter((r) => r.action_type in skill.parts.policy);
  if (!Object.keys(skill.parts.policy).length)
    return (
      <Section title="How much it may do alone">
        <p className="text-sm text-foreground/80">
          This skill only reads and prepares things for you. It sends nothing and changes nothing outside.
        </p>
      </Section>
    );
  return (
    <Section
      title="How much it may do alone"
      subtitle="It earns more by getting work right in a row, and drops back after a mistake"
      action={
        <Go to={areaPath(bid, "settings")} search={{ tab: "autonomy" }}>
          Change it in settings
        </Go>
      }
      flush
    >
      <Loaded query={rows} rows={2}>
        {() => (
          <ul className="divide-y divide-border border-t border-border">
            {mine.map((a) => (
              <li key={a.action_type} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3">
                <div className="min-w-0 flex-1 basis-56">
                  <p className="text-sm font-medium">{a.title}</p>
                  <p className="text-[13px] text-muted-foreground">{a.description}</p>
                  <p className="text-[13px] text-muted-foreground">
                    {a.total_runs
                      ? `Done ${formatNumber(a.total_runs)}, changed by you ${formatNumber(a.total_edits)}, turned down ${formatNumber(a.total_rejections)}, undone ${formatNumber(a.total_reversals)}.`
                      : "Not done yet."}
                    {a.promotion_pending ? " It has asked to do more alone: see your decisions." : ""}
                  </p>
                </div>
                <Pill word={levelWord(a.level)} />
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}

function Agreed({ bid, skill }: { bid: string; skill: string }) {
  const agreement = useApi<Agreement>(bpath(bid, "/activation"));
  const [open, setOpen] = useState(false);
  const { owner } = useWho(bid);
  const a = agreement.data;
  const mine = a?.packs?.find((p) => p.pack === skill);
  if (!a?.agreed || !mine) return null;
  return (
    <Section
      title="What you agreed"
      action={
        owner ? (
          <Button size="sm" onClick={() => setOpen(true)}>
            Change
          </Button>
        ) : null
      }
    >
      <div className="flex flex-wrap items-center gap-3 text-sm text-foreground/80">
        <Pill word={modeWord(mine.mode)} />
        {mine.mode === "off" ? null : limitText(mine, a.currency)}
      </div>
      {open ? <ChangeSheet bid={bid} skill={mine} agreement={a} onClose={() => setOpen(false)} /> : null}
    </Section>
  );
}

function Lessons({ bid, skill }: { bid: string; skill: string }) {
  const q = useApi<SkillLessons>(bpath(bid, `/playbooks/${encodeURIComponent(skill)}`));
  const versions = q.data?.versions ?? [];
  return (
    <Section title="What it learned" subtitle="Lessons from its own wins and misses, used only after your yes">
      <Loaded query={q} rows={2}>
        {() =>
          versions.length ? (
            <ul className="space-y-4">
              {versions.map((v) => (
                <li key={v.id}>
                  <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
                    <Pill word={lessonsWord(v.status)} />
                    {v.shipped_at ? `In use from ${formatDate(v.shipped_at)}` : null}
                    {v.decision_id ? <Go to={decisionPath(bid, v.decision_id)}>Open the decision</Go> : null}
                  </div>
                  <ul className="mt-1.5 list-disc space-y-1 ps-5 text-sm">
                    {v.lessons.map((l) => (
                      <li key={l}>{l}</li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-foreground/80">
              No lessons yet. They come once there is enough work to learn from.
            </p>
          )
        }
      </Loaded>
    </Section>
  );
}

function Corrections({ bid, skill }: { bid: string; skill: string }) {
  const list = useList<Correction>(bpath(bid, `/activation/cases?pack=${encodeURIComponent(skill)}`));
  return (
    <Section title="Your corrections" subtitle="Each new piece of this work is checked against these" flush>
      <LoadedList list={list} rows={2}>
        {(rows) =>
          rows.length ? (
            <>
              <ul className="divide-y divide-border border-t border-border">
                {rows.map((c) => (
                  <CorrectionRow key={c.id} bid={bid} c={c} />
                ))}
              </ul>
              <MoreButton list={list} />
            </>
          ) : (
            <p className="px-5 pb-5 text-sm text-foreground/80">
              None yet. When you change or turn down its work, the correction is kept here.
            </p>
          )
        }
      </LoadedList>
    </Section>
  );
}

export function SkillPage({ bid, skill }: { bid: string; skill: string }) {
  const q = useApi<Skill>(bpath(bid, `/packs/${encodeURIComponent(skill)}`));
  const words = useWords(bid);
  const module = q.data?.module;
  return (
    <div>
      <BackLink to={hubPath(bid, module)} label={module ? words.department(module) : "Your AI team"} />
      <Loaded query={q} rows={6}>
        {(s) => {
          const v = s.parts.verifier;
          const proofs = Object.entries(v.by_proof).filter(([, n]) => n > 0);
          return (
            <>
              <PageHeader
                title={s.title}
                subtitle={`Judged by: ${s.graded_by}`}
                actions={<Pill word={stageWord(s.stage)} />}
              />
              <Stats className="lg:grid-cols-3">
                <Stat
                  label="Results on record in 30 days"
                  value={formatNumber(v.proven)}
                  hint="Counted from your records"
                />
                <Stat
                  label="Said done, no result yet"
                  value={formatNumber(v.unproven)}
                  tone={v.unproven > 0 ? "warning" : undefined}
                />
                <Stat label="Remembered from past work" value={formatNumber(s.parts.memory.recent_cases)} />
              </Stats>
              <StepsSection bid={bid} skill={s.key} />
              <Agreed bid={bid} skill={s.key} />
              <Alone bid={bid} skill={s} />
              <Corrections bid={bid} skill={s.key} />
              <Lessons bid={bid} skill={s.key} />
              <Section title="Good to know">
                <Facts
                  rows={[
                    ["Works with", s.parts.tools.map(toolWord).join(", ")],
                    [
                      "Counts as a result",
                      proofs.length
                        ? proofs.map(([k, n]) => `${words.event(k.replace(/\[.*$/, ""))} (${n})`).join("; ")
                        : null,
                    ],
                    [
                      "A professional can take over",
                      s.parts.handshake ? (
                        <Go key="ask" to={areaPath(bid, "experts")} search={{ tab: "ask" }}>
                          Ask {expertWord(s.parts.handshake)}
                        </Go>
                      ) : null,
                    ],
                  ]}
                />
              </Section>
            </>
          );
        }}
      </Loaded>
    </div>
  );
}
