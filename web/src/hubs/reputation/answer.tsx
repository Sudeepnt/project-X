/** The answer to one review: approve it, change its words, paste it, or write a new one. */

import { useState } from "react";
import { HandHere } from "@/components/review";
import { Button, Field, platformLabel, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { gpath, useAction } from "@/lib/queries";
import { SayNo } from "./card";
import { touched, useYes } from "./data";
import { CopyButton, Note, Out, Reading } from "./parts";
import type { Review } from "./types";

export function AnswerBox({ bid, r }: { bid: string; r: Review }) {
  const [words, setWords] = useState<string | null>(null);
  const place = platformLabel(r.platform);
  const yes = useYes(bid, "Approved. Your answer is being prepared.", () => setWords(null));
  const done = useYes(bid, "Marked as answered");
  const pasted = useAction(() => api.post<Review>(gpath(bid, `/reviews/${r.id}/pasted`)), {
    invalidate: touched(bid),
    success: "Marked as answered",
  });
  const again = useAction(
    (text?: string) => api.post<Review>(gpath(bid, `/reviews/${r.id}/answer`), { text: text || null }),
    {
      invalidate: touched(bid),
      success: "Your answer is ready. Say yes when you are happy with it.",
      onSuccess: () => setWords(null),
    },
  );

  if (r.answer === "answered")
    return (
      <div className="mt-3 space-y-2">
        <p className="text-[13px] font-medium text-foreground/80">Your answer, {formatDate(r.replied_at)}</p>
        <Reading>{r.reply}</Reading>
      </div>
    );

  const byHand = r.answer === "by_hand" && !!r.decision_id;
  if (r.answer === "to_paste" || byHand)
    return (
      <div className="mt-3 space-y-3">
        <Reading>{byHand ? r.draft : r.reply}</Reading>
        <Note>
          We can't post on {place} for you yet. Copy your answer, paste it under the review, then tell us it is there.
        </Note>
        <div className="flex flex-wrap items-center gap-2">
          <CopyButton
            primary
            text={(byHand ? r.draft : r.reply) ?? ""}
            label="Copy the answer"
            done="Copied. Paste it under the review."
          />
          <Button
            size="sm"
            loading={pasted.isPending || done.isPending}
            onClick={() => (byHand ? done.mutate({ id: r.decision_id as string }) : pasted.mutate())}
          >
            I have pasted it
          </Button>
          {byHand ? <SayNo bid={bid} id={r.decision_id as string} label="Don't answer" /> : null}
          {r.url ? <Out href={r.url}>Open the review</Out> : null}
        </div>
        {byHand ? <HandHere bid={bid} id={r.decision_id} /> : null}
      </div>
    );

  if (r.answer === "sending") return <Note className="mt-3">You said yes. The answer is on its way.</Note>;

  const waiting = r.answer === "waiting" && r.decision_id;
  const text = words ?? (waiting ? (r.draft ?? "") : "");
  if (!waiting && words === null)
    return (
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <p className="text-sm text-foreground/80">
          {r.answer === "failed" ? "The answer could not be prepared." : "This review has no answer."}
        </p>
        <Button size="sm" loading={again.isPending} onClick={() => again.mutate(undefined)}>
          Draft an answer
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setWords("")}>
          Write my own
        </Button>
      </div>
    );

  const changed = waiting ? text.trim() !== (r.draft ?? "").trim() : true;
  return (
    <div className="mt-3 space-y-3">
      <Field
        label={waiting ? "Our draft of your answer" : "Your answer"}
        hint="Everyone who reads the review can see this. Change any word you like."
      >
        {(id) => (
          <Textarea
            id={id}
            maxLength={2000}
            className="min-h-20"
            value={text}
            onChange={(e) => setWords(e.target.value)}
          />
        )}
      </Field>
      <div className="flex flex-wrap items-center gap-2">
        {waiting ? (
          <Button
            size="sm"
            variant="primary"
            disabled={text.trim().length < 2}
            loading={yes.isPending}
            onClick={() =>
              yes.mutate({ id: r.decision_id as string, change: changed ? { text: text.trim() } : undefined })
            }
          >
            {changed ? "Approve my version" : "Approve this answer"}
          </Button>
        ) : (
          <>
            <Button
              size="sm"
              variant="primary"
              disabled={text.trim().length < 2}
              loading={again.isPending}
              onClick={() => again.mutate(text.trim())}
            >
              Save this answer
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setWords(null)}>
              Cancel
            </Button>
          </>
        )}
        {waiting ? <SayNo bid={bid} id={r.decision_id as string} label="Don't answer" /> : null}
      </div>
      {waiting ? <HandHere bid={bid} id={r.decision_id} /> : null}
    </div>
  );
}
