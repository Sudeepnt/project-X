/** One story: the words, and the email to each journalist, approved one by one. */
import { useState } from "react";
import { Loaded, Section } from "@/components/kit";
import { HandHere } from "@/components/review";
import { Badge, Button, EmptyState, Field, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { SayNo } from "./card";
import { touched, useYes } from "./data";
import { tabPath } from "./links";
import { Back, CopyButton, Go, Note, Pill, Reading, RecordHead } from "./parts";
import type { Pitch, Story } from "./types";
import { cardWord } from "./words";

function OneEmail({ bid, p }: { bid: string; p: Pitch }) {
  const [words, setWords] = useState<string | null>(null);
  const yes = useYes(bid, "Approved. The email is on its way.", () => setWords(null));
  const text = words ?? p.body;
  const changed = text.trim() !== p.body.trim();
  const done = useYes(bid, "Marked as sent");
  const open = p.status === "pending" && p.decision_id;
  const byHand = p.status === "by_hand" && p.decision_id;
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 text-sm font-medium break-words">
          {p.journalist ?? "Someone no longer on your list"}
          {p.outlet ? <span className="font-normal text-muted-foreground">, {p.outlet}</span> : null}
        </p>
        <Pill word={cardWord(p.status)} />
      </div>
      {open ? (
        <div className="mt-3 space-y-3">
          <Field label="The email" hint="Change any word you like before it goes.">
            {(id) => (
              <Textarea
                id={id}
                maxLength={6000}
                className="min-h-56"
                value={text}
                onChange={(e) => setWords(e.target.value)}
              />
            )}
          </Field>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="primary"
              disabled={!text.trim()}
              loading={yes.isPending}
              onClick={() =>
                yes.mutate({ id: p.decision_id as string, change: changed ? { body: text.trim() } : undefined })
              }
            >
              Approve and send
            </Button>
            <SayNo bid={bid} id={p.decision_id as string} label="Don't send this one" />
          </div>
          <HandHere bid={bid} id={p.decision_id} />
        </div>
      ) : (
        <Reading className="mt-3 max-h-60 overflow-y-auto">{p.body}</Reading>
      )}
      {byHand ? (
        <div className="mt-3 space-y-3">
          <Note>
            You chose to send these yourself. Copy the email, send it{p.email ? ` to ${p.email}` : ""}, then tell us.
          </Note>
          <div className="flex flex-wrap items-center gap-2">
            <CopyButton primary text={p.body} label="Copy the email" done="Copied" />
            <Button size="sm" loading={done.isPending} onClick={() => done.mutate({ id: byHand })}>
              I have sent it
            </Button>
            <SayNo bid={bid} id={byHand} label="Don't send this one" />
          </div>
          <HandHere bid={bid} id={byHand} />
        </div>
      ) : null}
    </li>
  );
}

export function StoryPage({ bid, id }: { bid: string; id: string }) {
  const list = useApi<{ items: Story[] }>(gpath(bid, "/press/stories"));
  const again = useAction(() => api.post<{ added: number }>(gpath(bid, `/press/stories/${id}/pitch`)), {
    invalidate: touched(bid),
    success: (r) =>
      r.added === 0
        ? "Nobody new on your list fits this story"
        : r.added === 1
          ? "1 more email is written"
          : `${formatNumber(r.added)} more emails are written`,
  });
  return (
    <div>
      <Back bid={bid} tab="press">
        Press and talks
      </Back>
      <Loaded query={list}>
        {(d) => {
          const s = d.items.find((x) => x.id === id);
          if (!s) return <EmptyState title="This is no longer here" body="The story may have been removed." />;
          return (
            <>
              <RecordHead title={s.headline} under={<span>Started {formatDate(s.created_at)}</span>} />
              <Section title="The story">
                <p className="text-sm leading-relaxed break-words whitespace-pre-wrap">{s.angle}</p>
                {s.keywords.length ? (
                  <p className="mt-3 flex flex-wrap gap-1.5">
                    {s.keywords.map((k) => (
                      <Badge key={k}>{k}</Badge>
                    ))}
                  </p>
                ) : null}
              </Section>
              <Section
                title="Who it is offered to"
                subtitle="Each email is sent only after your yes."
                action={
                  <Button size="sm" loading={again.isPending} onClick={() => again.mutate()}>
                    Look for more journalists
                  </Button>
                }
                flush
              >
                {s.pitches.length ? (
                  <ul className="divide-y divide-border border-t border-border">
                    {s.pitches.map((p) => (
                      <OneEmail key={p.id} bid={bid} p={p} />
                    ))}
                  </ul>
                ) : (
                  <div className="px-5 pb-5">
                    <Note>
                      Nobody on your list writes about this, or they were written to in the last month.{" "}
                      <Go to={tabPath(bid, "press")}>Add a journalist</Go>, then look again.
                    </Note>
                  </div>
                )}
              </Section>
            </>
          );
        }}
      </Loaded>
    </div>
  );
}
