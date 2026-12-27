/** The brief for one meeting: everything worth knowing before you walk in. */
import { useState } from "react";
import { Facts, Loaded, Section } from "@/components/kit";
import { Button, PageHeader } from "@/components/ui";
import { formatDate, formatMoney } from "@/lib/format";
import { useApi } from "@/lib/queries";
import { spath } from "./data";
import { FactList, useLookUp } from "./lead";
import { Fit } from "./leads";
import { otherRecord, ownRecord } from "./links";
import { NotesForm } from "./meeting-forms";
import { Back, Go, Note } from "./parts";
import type { Brief, Overview } from "./types";
import { when } from "./words";

export function MeetingPage({ bid, id, info }: { bid: string; id: string; info: Overview }) {
  const query = useApi<Brief>(spath(bid, `/meetings/${id}/brief`));
  return (
    <div>
      <Back bid={bid} tab="meetings">
        Meetings
      </Back>
      <Loaded query={query}>{(b) => <BriefView bid={bid} id={id} b={b} info={info} />}</Loaded>
    </div>
  );
}

function tickets(n: number): string {
  return n === 1 ? "1 question waiting for an answer" : `${n} questions waiting for an answer`;
}

function BriefView({ bid, id, b, info }: { bid: string; id: string; b: Brief; info: Overview }) {
  const [noting, setNoting] = useState(false);
  const look = useLookUp(bid, b.contact_id);
  const calendar = otherRecord(bid, "calendar_event", id);
  const name = b.who.company ?? b.who.name ?? "This person";
  return (
    <>
      <PageHeader
        title={b.meeting}
        subtitle={when(b.starts_at, info.timezone)}
        actions={
          <Button variant="primary" onClick={() => setNoting(true)}>
            Add meeting notes
          </Button>
        }
      />
      {b.unpaid_minor > 0 ? (
        <Note tone="warning" className="mb-5">
          <span className="font-medium">{`They owe you ${formatMoney(b.unpaid_minor, info.currency)}.`}</span> A good
          moment to ask about it.
        </Note>
      ) : null}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="min-w-0">
          <Section title="What we know">
            {b.research.length ? (
              <FactList facts={b.research} />
            ) : (
              <div className="space-y-3">
                <p className="text-sm text-foreground/80">
                  {b.fit ? "Nothing was found about them." : "Nobody has looked them up yet."}
                </p>
                {b.fit ? null : (
                  <Button variant="primary" loading={look.isPending} onClick={() => look.mutate()}>
                    Find out about them
                  </Button>
                )}
              </div>
            )}
          </Section>
          <Section title="Open deals" flush={b.open_deals.length > 0}>
            {b.open_deals.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {b.open_deals.map((d) => (
                  <li key={d.id ?? d.title} className="px-5 py-3 text-sm">
                    <div className="flex items-baseline justify-between gap-4">
                      {d.id ? <Go to={ownRecord(bid, d.id)}>{d.title}</Go> : <span>{d.title}</span>}
                      <span className="shrink-0 font-medium tabular">
                        {d.value_minor ? formatMoney(d.value_minor, d.currency) : "No value"}
                      </span>
                    </div>
                    <p className="text-[13px] text-muted-foreground">
                      {[d.stage_label ?? null, d.next ? `Next: ${d.next}` : "No next step"].filter(Boolean).join(" · ")}
                    </p>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-foreground/80">None open with them right now.</p>
            )}
          </Section>
          <Section title="Last time you spoke">
            {b.last_notes.length ? (
              <ul className="space-y-3">
                {b.last_notes.map((n) => (
                  <li key={n.at} className="rounded-xl bg-muted px-4 py-3">
                    <p className="text-xs text-muted-foreground">
                      {formatDate(n.at, { day: "numeric", month: "short", year: "numeric" })}
                    </p>
                    <p className="mt-1 whitespace-pre-wrap break-words text-sm">{n.text}</p>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-foreground/80">No notes yet. After the meeting, write down what was said.</p>
            )}
          </Section>
        </div>
        <div className="min-w-0">
          <Section title="Who you are meeting">
            <Facts
              rows={[
                [
                  "Name",
                  <Go key="n" to={ownRecord(bid, b.contact_id)}>
                    {b.who.name ?? name}
                  </Go>,
                ],
                ["Job", b.who.title],
                ["Business", b.who.company],
                ["How well they fit", <Fit key="f" score={b.fit?.score ?? null} />],
                ["Support", b.open_tickets ? tickets(b.open_tickets) : null],
              ]}
            />
            {calendar ? (
              <p className="mt-3 text-sm">
                <Go to={calendar}>Move or cancel it in your calendar</Go>
              </p>
            ) : null}
          </Section>
        </div>
      </div>
      <NotesForm bid={bid} open={noting} onClose={() => setNoting(false)} meeting={{ id, title: b.meeting }} />
    </>
  );
}
