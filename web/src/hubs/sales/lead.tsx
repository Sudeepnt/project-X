/** One person who might buy: what is known about them, the first email, their deals, meetings and notes. */
import { useState } from "react";
import { Facts, FormSheet, Loaded, Section } from "@/components/kit";
import { OnYourWebsite } from "@/components/on-your-website";
import { Button, EmptyState, Field, PageHeader, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatMoney, timeAgo } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { spath, touched } from "./data";
import { NewDeal } from "./deal-forms";
import { Fit } from "./leads";
import { ownRecord, personPath } from "./links";
import { NotesForm, PlanMeeting } from "./meeting-forms";
import { MeetingRows } from "./meetings";
import { Back, Go, Note, NoteList, Pill, personName, useGo, WaitingForYes } from "./parts";
import type { FirstEmail, Lead, Overview, Partner, Research } from "./types";
import { cameFrom, dealWord, emailWord, factSource } from "./words";

export function LeadPage({ bid, id, info }: { bid: string; id: string; info: Overview }) {
  const query = useApi<Lead>(spath(bid, `/leads/${id}`), { refetchInterval: 15_000 });
  return (
    <div>
      <Back bid={bid} tab="leads">
        Leads
      </Back>
      <Loaded query={query}>{(p) => <LeadView key={p.id} bid={bid} p={p} info={info} />}</Loaded>
    </div>
  );
}

type Open = "deal" | "meeting" | "notes" | "partner" | null;

function LeadView({ bid, p, info }: { bid: string; p: Lead; info: Overview }) {
  const go = useGo();
  const [open, setOpen] = useState<Open>(null);
  return (
    <>
      <PageHeader
        title={personName(p)}
        subtitle={[p.company ? p.name : null, p.job_title].filter(Boolean).join(", ") || undefined}
        actions={
          <>
            <Button onClick={() => setOpen("meeting")}>Plan a meeting</Button>
            <Button variant="primary" onClick={() => setOpen("deal")}>
              Start a deal
            </Button>
          </>
        }
      />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="min-w-0">
          <About bid={bid} id={p.id} card={p.research} />
          <FirstEmails bid={bid} p={p} />
          <Section title="Deals" flush={p.deals.length > 0}>
            {p.deals.length ? (
              <ul className="divide-y divide-hairline border-t border-hairline">
                {p.deals.map((d) => (
                  <li key={d.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 py-3">
                    <span className="min-w-0">
                      <Go to={ownRecord(bid, d.id)}>{d.title}</Go>
                      <span className="block text-[13px] text-muted">
                        {[d.value_minor ? formatMoney(d.value_minor, d.currency) : "No value set", d.stage_label].join(
                          " · ",
                        )}
                      </span>
                    </span>
                    <Pill word={dealWord(d.status)} />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[14px] text-text-2">
                No deal with them yet. Start one when you know what they might buy.
              </p>
            )}
          </Section>
          <Section
            title="Meetings and notes"
            action={
              <Button size="sm" onClick={() => setOpen("notes")}>
                Add notes
              </Button>
            }
          >
            {p.meetings.length ? (
              <div className="mb-4 overflow-hidden rounded-[14px] ring-1 ring-hairline">
                <MeetingRows bid={bid} rows={p.meetings} zone={info.timezone} nameless />
              </div>
            ) : null}
            {p.meeting_notes.length ? (
              <NoteList notes={p.meeting_notes} zone={info.timezone} />
            ) : (
              <p className="text-[14px] text-text-2">
                {p.meetings.length ? "No notes yet." : "You have not met them yet, and nothing is written down."}
              </p>
            )}
          </Section>
        </div>
        <div className="min-w-0">
          <Section title="Details">
            <Facts
              rows={[
                ["Email", p.email ?? "None"],
                ["Business", p.company],
                ["Job", p.job_title],
                ["Came from", p.partner ? p.partner.name : p.source ? cameFrom(p.source) : null],
                ["Added", formatDate(p.created_at, { day: "numeric", month: "short", year: "numeric" })],
                ["Last activity", p.last_activity_at ? timeAgo(p.last_activity_at) : "None yet"],
              ]}
            />
            <div className="mt-4 space-y-4 empty:hidden">
              <OnYourWebsite bid={bid} contactId={p.id} />
            </div>
            <p className="mt-3 text-[14px]">
              <Go to={personPath(bid, p.id)}>Everything about them, and change their details</Go>
            </p>
          </Section>
          <SentBy bid={bid} p={p} onPick={() => setOpen("partner")} />
        </div>
      </div>
      <NewDeal
        bid={bid}
        info={info}
        person={p}
        open={open === "deal"}
        onClose={() => setOpen(null)}
        onMade={(d) => go(ownRecord(bid, d.id))}
      />
      <PlanMeeting bid={bid} info={info} person={p} open={open === "meeting"} onClose={() => setOpen(null)} />
      <NotesForm bid={bid} person={p} open={open === "notes"} onClose={() => setOpen(null)} />
      <PickPartner bid={bid} p={p} open={open === "partner"} onClose={() => setOpen(null)} />
    </>
  );
}

/* ------------------------------------------------------------------ what we know */

export function FactList({ facts }: { facts: Research["facts"] }) {
  return (
    <ul className="space-y-2.5">
      {facts.map((f) => (
        <li key={`${f.source} ${f.fact}`} className="text-[14.5px]">
          <span className="break-words">{f.fact}</span>
          <span className="block text-[12.5px] text-muted">{factSource(f.source)}</span>
        </li>
      ))}
    </ul>
  );
}

export function useLookUp(bid: string, id: string) {
  return useAction(() => api.post<Research>(spath(bid, `/research/${id}`)), {
    invalidate: touched(bid),
    success: "Looked up",
  });
}

function About({ bid, id, card }: { bid: string; id: string; card: Research | null }) {
  const look = useLookUp(bid, id);
  return (
    <Section
      title="What we know"
      subtitle={card ? `Looked up ${timeAgo(card.updated_at)}` : undefined}
      action={
        card ? (
          <Button size="sm" loading={look.isPending} onClick={() => look.mutate()}>
            Look again
          </Button>
        ) : null
      }
    >
      {card ? (
        <div className="grid gap-5 sm:grid-cols-2">
          <div>
            <p className="flex items-center gap-2 text-[14px] font-medium">
              How well they fit <Fit score={card.fit_score} />
            </p>
            {card.fit_reasons.length ? (
              <ul className="mt-2 list-disc space-y-1 ps-5 text-[14px] text-text-2">
                {card.fit_reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-[14px] text-text-2">Nothing matches who you sell to.</p>
            )}
          </div>
          <div>
            {card.facts.length ? (
              <FactList facts={card.facts} />
            ) : (
              <p className="text-[14px] text-text-2">
                Nothing found yet. A job, a business name or a work email gives more to go on.
              </p>
            )}
            {card.website ? (
              <a
                href={card.website}
                target="_blank"
                rel="noreferrer"
                className="mt-3 inline-block text-[14px] font-medium text-accent underline-offset-4 hover:underline"
              >
                Open their website
              </a>
            ) : null}
          </div>
        </div>
      ) : (
        <EmptyState
          title="Not looked up yet"
          body="We read what you already have about them and their own homepage, and work out how well they fit who you sell to."
          action={
            <Button variant="primary" loading={look.isPending} onClick={() => look.mutate()}>
              Find out about them
            </Button>
          }
        />
      )}
    </Section>
  );
}

/* ------------------------------------------------------------------ the first email */

/** The server's reason, as part of this page's own sentence. */
function FirstEmails({ bid, p }: { bid: string; p: Lead }) {
  const waiting = p.first_emails.find((e) => e.status === "draft" && e.decision_id);
  const write = useAction(() => api.post<FirstEmail>(spath(bid, `/outreach/${p.id}`)), {
    invalidate: touched(bid),
    success: (e) => (e.decision_id ? "Written. It goes out once you say yes." : "Written. It was not sent."),
  });
  return (
    <Section
      title="First email"
      subtitle="A short, personal hello to someone you have not written to before."
      action={
        waiting || p.why_no_email || !p.first_emails.length ? null : (
          <Button size="sm" loading={write.isPending} onClick={() => write.mutate()}>
            Write another
          </Button>
        )
      }
    >
      {p.why_no_email ? (
        <Note className="mb-3">{`We can't send a first email: ${p.why_no_email.charAt(0).toLowerCase()}${p.why_no_email.slice(1)}.`}</Note>
      ) : null}
      {p.first_emails.length ? (
        <ul className="space-y-3">
          {p.first_emails.map((e) => (
            <li key={e.id} className="rounded-[14px] bg-fill-2 px-4 py-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-[14.5px] font-medium">{e.subject}</p>
                <Pill word={emailWord(e)} />
              </div>
              <p className="mt-2 whitespace-pre-wrap break-words text-[14px] text-text-2">{e.body.trim()}</p>
              {e.sent_at ? <p className="mt-2 text-[12.5px] text-muted">{`Sent ${timeAgo(e.sent_at)}`}</p> : null}
            </li>
          ))}
        </ul>
      ) : p.why_no_email ? null : (
        <div className="space-y-3">
          <p className="text-[14px] text-text-2">
            {p.research
              ? "Written from what we know about them and what you sell. You read it and can change it before it goes."
              : "Find out about them first and the email can say something about their business."}
          </p>
          <Button
            variant={p.research ? "primary" : "secondary"}
            loading={write.isPending}
            onClick={() => write.mutate()}
          >
            Write a first email
          </Button>
        </div>
      )}
      {waiting?.decision_id ? (
        <WaitingForYes bid={bid} decisionId={waiting.decision_id} className="mt-3">
          You can change the words there before it goes.
        </WaitingForYes>
      ) : null}
    </Section>
  );
}

/* ------------------------------------------------------------------ sent by a partner */

function SentBy({ bid, p, onPick }: { bid: string; p: Lead; onPick: () => void }) {
  const undo = useAction((partnerId: string) => api.delete(spath(bid, `/partners/${partnerId}/people/${p.id}`)), {
    invalidate: touched(bid),
    success: "Saved",
  });
  return (
    <Section title="Sent by a partner?">
      {p.partner ? (
        <div className="space-y-3 text-[14px]">
          <p>{`${p.partner.name} sent them. When a deal is won, their share is worked out for you.`}</p>
          <Button
            size="sm"
            loading={undo.isPending}
            onClick={async () => {
              const partner = p.partner;
              if (!partner) return;
              const yes = await ask({
                title: `Didn't ${partner.name} send them?`,
                body: "Deals won from now on earn them nothing. A share already worked out stays.",
                confirmLabel: "They didn't",
              });
              if (yes) undo.mutate(partner.id);
            }}
          >
            They didn't
          </Button>
        </div>
      ) : (
        <div className="space-y-3 text-[14px] text-text-2">
          <p>If somebody sent them to you, say who before the deal is won, so their share is worked out.</p>
          <Button size="sm" onClick={onPick}>
            Say who sent them
          </Button>
        </div>
      )}
    </Section>
  );
}

function PickPartner({ bid, p, open, onClose }: { bid: string; p: Lead; open: boolean; onClose: () => void }) {
  const list = useApi<{ items: Partner[] }>(open ? spath(bid, "/partners") : null);
  const active = (list.data?.items ?? []).filter((x) => x.status !== "paused");
  const [picked, setPicked] = useState("");
  const chosen = picked || active[0]?.id || "";
  const save = useAction(() => api.post(spath(bid, `/partners/${chosen}/people/${p.id}`)), {
    invalidate: touched(bid),
    success: "Saved",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Who sent them?"
      subtitle={personName(p)}
      submit="Save"
      pending={save.isPending}
      disabled={!chosen}
      onSubmit={() => save.mutate()}
    >
      <Loaded query={list} rows={1}>
        {() =>
          active.length ? (
            <Field label="Partner" hint="Their share is taken from deals won from now on.">
              {(id) => (
                <Select id={id} value={chosen} onChange={(e) => setPicked(e.target.value)}>
                  {active.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ) : (
            <Note>You have no partners yet. Add one under Partners first.</Note>
          )
        }
      </Loaded>
    </FormSheet>
  );
}
