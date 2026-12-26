/** Meetings with customers: a brief before each one, notes after. */
import { CalendarClock, Plus } from "lucide-react";
import { useState } from "react";
import { LoadedList, Section } from "@/components/kit";
import { Button, EmptyState } from "@/components/ui";
import { useList } from "@/lib/queries";
import { spath } from "./data";
import { ownRecord } from "./links";
import { NotesForm, PlanMeeting } from "./meeting-forms";
import { Go } from "./parts";
import type { Meeting, Overview } from "./types";
import { when } from "./words";

function noted(n: number): string | null {
  if (!n) return null;
  return n === 1 ? "1 note" : `${n} notes`;
}

export function MeetingRows({
  bid,
  rows,
  zone,
  nameless,
  onNotes,
}: {
  bid: string;
  rows: Meeting[];
  zone: string;
  /** On the person's own page their name says nothing new. */
  nameless?: boolean;
  onNotes?: (m: Meeting) => void;
}) {
  return (
    <ul className="divide-y divide-hairline">
      {rows.map((m) => (
        <li key={m.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3">
          <div className="min-w-0 flex-1 basis-56">
            <Go to={ownRecord(bid, m.id)} className="text-[14.5px] break-words">
              {m.title}
            </Go>
            <p className="text-[13px] text-muted">
              {[
                when(m.starts_at, zone),
                nameless
                  ? null
                  : [m.person_name, m.customer_name !== m.person_name ? m.customer_name : null]
                      .filter(Boolean)
                      .join(", "),
                m.location,
                noted(m.notes),
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>
          {onNotes ? (
            <Button size="sm" onClick={() => onNotes(m)}>
              Add notes
            </Button>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

function More({ list }: { list: { hasMore: boolean; loadingMore: boolean; more: () => unknown } }) {
  if (!list.hasMore) return null;
  return (
    <div className="border-t border-hairline px-5 py-3 text-center">
      <Button variant="ghost" size="sm" loading={list.loadingMore} onClick={() => list.more()}>
        Show more
      </Button>
    </div>
  );
}

export function MeetingsTab({ bid, info }: { bid: string; info: Overview }) {
  const [planning, setPlanning] = useState(false);
  const [noting, setNoting] = useState<Meeting | null>(null);
  const ahead = useList<Meeting>(spath(bid, "/meetings?when=ahead&limit=20"));
  const past = useList<Meeting>(spath(bid, "/meetings?when=past&limit=10"));
  return (
    <>
      <Section
        title="Coming up"
        subtitle="Open a meeting for its brief: who they are, their deals, what they owe and what was said last time."
        action={
          <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setPlanning(true)}>
            Plan a meeting
          </Button>
        }
        flush
      >
        <LoadedList list={ahead} rows={2}>
          {(rows) =>
            rows.length ? (
              <div className="border-t border-hairline">
                <MeetingRows bid={bid} rows={rows} zone={info.timezone} />
                <More list={ahead} />
              </div>
            ) : (
              <EmptyState
                icon={<CalendarClock className="size-5" aria-hidden />}
                title="No meetings with customers coming up"
                body="Plan one with a lead or a customer, and a brief is ready before you meet."
                action={
                  <Button variant="primary" onClick={() => setPlanning(true)}>
                    Plan a meeting
                  </Button>
                }
              />
            )
          }
        </LoadedList>
      </Section>
      <Section
        title="Behind you"
        subtitle="Write down what was said while you remember it. Lines that start with TODO become reminders."
        flush
      >
        <LoadedList list={past} rows={2}>
          {(rows) =>
            rows.length ? (
              <div className="border-t border-hairline">
                <MeetingRows bid={bid} rows={rows} zone={info.timezone} onNotes={setNoting} />
                <More list={past} />
              </div>
            ) : (
              <p className="px-5 pb-5 text-[14px] text-text-2">
                Meetings show here when they are over, ready for your notes.
              </p>
            )
          }
        </LoadedList>
      </Section>
      <PlanMeeting bid={bid} info={info} open={planning} onClose={() => setPlanning(false)} />
      <NotesForm bid={bid} open={!!noting} onClose={() => setNoting(null)} meeting={noting ?? undefined} />
    </>
  );
}
