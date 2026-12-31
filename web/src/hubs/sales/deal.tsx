/** One deal: what to do next, its stage, its proposals, what was said, and what came of it. */
import { CircleAlert, Pencil } from "lucide-react";
import { useEffect, useState } from "react";
import { Facts, Loaded, Section } from "@/components/kit";
import { OwnOn } from "@/components/own/on";
import { Button, PageHeader, Textarea } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDate, formatDay, formatMoney } from "@/lib/format";
import { useApi } from "@/lib/queries";
import { spath } from "./data";
import { EditDeal, FIX_FOR, type Fix, FixSheet, useChangeDeal, useCloseDeal } from "./deal-forms";
import { otherRecord, ownRecord } from "./links";
import { NotesForm, PlanMeeting } from "./meeting-forms";
import { Back, Go, Note, NoteList, Pill, personName } from "./parts";
import { WriteProposal } from "./proposal-form";
import { ProposalSheet } from "./proposal-sheet";
import type { FullDeal, Overview, Proposal } from "./types";
import { adviceFor, dealTypeWord, dealWord, madeWord, proposalWord, when } from "./words";

export function DealPage({ bid, id, info }: { bid: string; id: string; info: Overview }) {
  // A yes given elsewhere, or a customer's answer, changes this page: read it again now and then.
  const query = useApi<FullDeal>(spath(bid, `/deals/${id}`), { refetchInterval: 15_000 });
  return (
    <div>
      <Back bid={bid} tab="deals">
        Deals
      </Back>
      <Loaded query={query}>
        {(d) => <DealView key={d.id} bid={bid} d={d} info={info} refetch={() => void query.refetch()} />}
      </Loaded>
    </div>
  );
}

type Open = "edit" | "propose" | "notes" | "meeting" | null;

function DealView({ bid, d, info, refetch }: { bid: string; d: FullDeal; info: Overview; refetch: () => void }) {
  const [open, setOpen] = useState<Open>(null);
  const [fix, setFix] = useState<Fix | null>(null);
  const [reading, setReading] = useState<Proposal | null>(null);
  const close = useCloseDeal(bid, refetch);
  const move = useChangeDeal(bid, d.id, "Deal moved");
  const isOpen = d.status === "open";
  const accepted = isOpen && d.proposals.some((p) => p.status === "accepted");
  const stages = d.pipeline?.stages.filter((s) => s.kind === "open") ?? [];
  const at = stages.findIndex((s) => s.key === d.stage_key);
  return (
    <>
      <PageHeader
        title={d.title}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Pill word={dealWord(d.status)} />
            <span className="font-semibold text-foreground tabular">
              {d.value_minor ? formatMoney(d.value_minor, d.currency) : "No value set"}
            </span>
            {d.person ? <Go to={ownRecord(bid, d.person.id)}>{personName(d.person)}</Go> : null}
          </span>
        }
        actions={
          isOpen ? (
            <>
              <Button variant="ghost" disabled={close.pending} onClick={() => close.lost(d)}>
                Close as lost
              </Button>
              <Button disabled={close.pending} onClick={() => close.won(d)}>
                It's won
              </Button>
              <Button variant="primary" onClick={() => setOpen("propose")}>
                Write a proposal
              </Button>
            </>
          ) : null
        }
      />
      {accepted ? (
        <Note className="mb-5">
          <span className="font-medium text-foreground">The customer accepted your proposal.</span> Mark the deal as won
          and the job, the kick-off meeting and the agreement are prepared.{" "}
          <button type="button" className="font-medium text-link hover:underline" onClick={() => close.won(d)}>
            Mark as won
          </button>
        </Note>
      ) : null}
      {d.status === "won" ? (
        <Note className="mb-5">
          {d.won_at ? `Won on ${when(d.won_at, info.timezone, false)}.` : "This deal is won."}
        </Note>
      ) : null}
      {d.status === "lost" ? (
        <Note className="mb-5">
          {d.lost_reason ? `Lost: ${d.lost_reason}` : "Closed as lost, with no reason given."}
        </Note>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="min-w-0">
          {isOpen ? (
            <Section
              title="Next step"
              action={
                <Button size="sm" onClick={() => setFix("next_step")}>
                  {d.next_action ? "Change" : "Set the next step"}
                </Button>
              }
            >
              {d.next_action ? (
                <p className="text-sm">
                  {d.next_action}
                  <span className="block text-[13px] text-muted-foreground">
                    {d.next_action_at ? `By ${when(d.next_action_at, info.timezone, false)}` : "No day set"}
                  </span>
                </p>
              ) : (
                <p className="text-sm text-foreground/80">Nobody has said what happens next.</p>
              )}
              {d.issues?.length ? (
                <ul className="mt-4 space-y-2">
                  {d.issues.map((i) => {
                    const how = FIX_FOR[i.kind];
                    return (
                      <li
                        key={i.kind}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-warning/12 px-3.5 py-2.5"
                      >
                        <span className="flex min-w-0 flex-1 basis-56 items-start gap-2.5">
                          <CircleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
                          <span className="min-w-0">
                            <span className="block text-sm font-medium">{i.detail}</span>
                            <span className="block text-[13px] text-foreground/80">{adviceFor(i.kind)}</span>
                          </span>
                        </span>
                        {how && how.fix !== "next_step" ? (
                          <Button size="sm" onClick={() => setFix(how.fix)}>
                            {how.label}
                          </Button>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
              ) : null}
            </Section>
          ) : null}

          <Section title={isOpen ? "How far it is" : "Open it again"}>
            {isOpen ? null : (
              <p className="mb-3 text-sm text-foreground/80">
                If it is alive after all, pick the stage it is at. What was already prepared stays as it is.
              </p>
            )}
            <fieldset className="flex flex-wrap gap-2">
              <legend className="sr-only">Stage</legend>
              {stages.map((s, i) => (
                <button
                  key={s.key}
                  type="button"
                  aria-pressed={isOpen && s.key === d.stage_key}
                  disabled={move.isPending || (isOpen && s.key === d.stage_key)}
                  onClick={() => move.mutate({ stage_key: s.key })}
                  className={cn(
                    "rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors",
                    isOpen && i === at
                      ? "bg-primary text-primary-foreground"
                      : isOpen && i < at
                        ? "bg-accent text-link"
                        : "bg-muted text-foreground/80 hover:bg-accent",
                  )}
                >
                  {s.label}
                </button>
              ))}
            </fieldset>
          </Section>

          <Section
            title="Proposals"
            subtitle={d.proposals.length ? undefined : "An offer with a price the customer can accept online."}
            action={
              isOpen && d.proposals.length ? (
                <Button size="sm" onClick={() => setOpen("propose")}>
                  Write another
                </Button>
              ) : null
            }
            flush={d.proposals.length > 0}
          >
            {d.proposals.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {d.proposals.map((p) => (
                  <li key={p.id}>
                    <button
                      type="button"
                      onClick={() => setReading(p)}
                      className="flex w-full flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 py-3 text-start hover:bg-muted focus-visible:bg-muted"
                    >
                      <span className="min-w-0">
                        <span className="block text-sm font-medium">{p.quote_number ?? "Proposal"}</span>
                        <span className="block text-[13px] text-muted-foreground">{`Written ${formatDate(p.created_at)}`}</span>
                      </span>
                      <span className="flex items-center gap-3">
                        <span className="tabular">
                          {p.total_minor === null ? "" : formatMoney(p.total_minor, p.currency ?? undefined)}
                        </span>
                        <Pill word={proposalWord(p)} />
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-foreground/80">
                {isOpen ? "None written yet. Nothing goes out before you say yes." : "None were written."}
              </p>
            )}
          </Section>

          <Section
            title="What was said"
            action={
              <Button size="sm" onClick={() => setOpen("notes")}>
                Add meeting notes
              </Button>
            }
          >
            <OwnNotes bid={bid} deal={d} />
            {d.meeting_notes.length ? (
              <div className="mt-5">
                <NoteList notes={d.meeting_notes} zone={info.timezone} />
              </div>
            ) : null}
          </Section>
        </div>

        <div className="min-w-0">
          <Section
            title="Details"
            action={
              <Button
                size="sm"
                variant="ghost"
                icon={<Pencil className="size-3.5" aria-hidden />}
                onClick={() => setOpen("edit")}
              >
                Change
              </Button>
            }
          >
            <Facts
              rows={[
                [
                  "Customer",
                  d.person ? (
                    <Go key="p" to={ownRecord(bid, d.person.id)}>
                      {personName(d.person)}
                    </Go>
                  ) : (
                    "Nobody yet"
                  ),
                ],
                ["Person", d.person?.company ? d.person.name : null],
                ["Email", d.person?.email],
                ["Value, before tax", d.value_minor ? formatMoney(d.value_minor, d.currency) : "Not set"],
                ["Expected to close", d.expected_close ? formatDay(d.expected_close) : "No date"],
                ["Kind of sale", dealTypeWord(d.deal_type)],
                ["Board", d.pipeline_name],
                ["At this stage since", when(d.stage_entered_at, info.timezone, false)],
              ]}
            />
            {isOpen && d.person ? (
              <Button size="sm" className="mt-3" onClick={() => setOpen("meeting")}>
                Plan a meeting
              </Button>
            ) : null}
          </Section>
          <div className="mb-4 flex flex-col gap-4 empty:hidden">
            <OwnOn bid={bid} kind="deal" id={d.id} name={d.title} />
          </div>
          {d.made.length ? (
            <Section title="What came of it">
              <ul className="space-y-2.5 text-sm">
                {d.made.map((m) => {
                  const to = m.kind === "meeting" ? ownRecord(bid, m.id) : otherRecord(bid, m.kind, m.id);
                  return (
                    <li key={m.id}>
                      <span className="block text-xs text-muted-foreground">{madeWord(m.kind)}</span>
                      {to ? <Go to={to}>{m.name}</Go> : m.name}
                    </li>
                  );
                })}
              </ul>
            </Section>
          ) : null}
        </div>
      </div>

      <EditDeal bid={bid} deal={d} person={d.person} open={open === "edit"} onClose={() => setOpen(null)} />
      <FixSheet bid={bid} info={info} deal={fix ? d : null} fix={fix} onClose={() => setFix(null)} />
      <WriteProposal bid={bid} info={info} deal={d} open={open === "propose"} onClose={() => setOpen(null)} />
      <NotesForm bid={bid} open={open === "notes"} onClose={() => setOpen(null)} deal={d} />
      <PlanMeeting
        bid={bid}
        info={info}
        person={d.person}
        title={d.title}
        open={open === "meeting"}
        onClose={() => setOpen(null)}
      />
      {reading ? <ProposalSheet bid={bid} proposal={reading} onClose={() => setReading(null)} /> : null}
    </>
  );
}

/** The deal's own running note. */
function OwnNotes({ bid, deal }: { bid: string; deal: FullDeal }) {
  const [text, setText] = useState(deal.notes ?? "");
  const saved = deal.notes ?? "";
  useEffect(() => setText(saved), [saved]);
  const save = useChangeDeal(bid, deal.id, "Notes saved");
  return (
    <div>
      <Textarea
        aria-label="Notes about this deal"
        placeholder="Anything worth remembering about this deal"
        maxLength={10_000}
        className="min-h-20"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {text.trim() !== saved.trim() ? (
        <div className="mt-2 flex justify-end gap-2">
          <Button size="sm" variant="ghost" onClick={() => setText(saved)}>
            Undo
          </Button>
          <Button
            size="sm"
            variant="primary"
            loading={save.isPending}
            onClick={() => save.mutate({ notes: text.trim() || null })}
          >
            Save notes
          </Button>
        </div>
      ) : null}
    </div>
  );
}
