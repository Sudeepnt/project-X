/** Every question asked and what came back, newest first. Tap one to read its answer again. */
import { MessageCircleQuestion } from "lucide-react";
import { useState } from "react";
import { LoadedList } from "@/components/kit";
import { Badge, Button, EmptyState } from "@/components/ui";
import { timeAgo } from "@/lib/format";
import { AnswerBody, askedBy } from "./Answer";
import { type Place, stillWorking, useQuestion, useQuestions } from "./data";
import type { Question } from "./types";
import { statusWord } from "./words";

function Row({ q: listed, place, onAgain }: { q: Question; place: Place; onAgain?: (text: string) => void }) {
  const [open, setOpen] = useState(false);
  // A question that was still being worked out when the list was read keeps reading itself until it is done.
  const live = useQuestion(place, stillWorking(listed) ? listed.id : null);
  const q = live.data ?? listed;
  const word = statusWord(q.status);
  const gist = q.status === "answered" ? q.answer?.headline : q.reply;
  return (
    <li className="border-t border-hairline first:border-t-0">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex w-full flex-col gap-1 px-5 py-3.5 text-start hover:bg-fill-2 sm:flex-row sm:items-start sm:gap-4"
      >
        <span className="min-w-0 flex-1">
          <span className="block break-words text-[14.5px] font-medium">{q.text}</span>
          {gist && !open ? <span className="mt-0.5 line-clamp-2 text-[13.5px] text-text-2">{gist}</span> : null}
          <span className="mt-1 block text-[12.5px] text-muted">
            {askedBy(q, place.desk)} · {timeAgo(q.asked_at)}
          </span>
        </span>
        <Badge tone={word.tone} className="self-start">
          {word.label}
        </Badge>
      </button>
      {open ? (
        <div className="px-5 pb-4">
          <AnswerBody q={q} onAgain={onAgain} bare />
        </div>
      ) : null}
    </li>
  );
}

export function QuestionHistory({
  place,
  onAgain,
  empty,
}: {
  place: Place;
  onAgain?: (text: string) => void;
  empty?: string;
}) {
  const list = useQuestions(place);
  return (
    <LoadedList list={list} rows={3}>
      {(rows) =>
        rows.length ? (
          <>
            <ul>
              {rows.map((q) => (
                <Row key={q.id} q={q} place={place} onAgain={onAgain} />
              ))}
            </ul>
            {list.hasMore ? (
              <div className="border-t border-hairline px-5 py-3">
                <Button size="sm" variant="ghost" loading={list.loadingMore} onClick={() => list.more()}>
                  Show more
                </Button>
              </div>
            ) : null}
          </>
        ) : (
          <EmptyState
            icon={<MessageCircleQuestion className="size-6" />}
            title="Nothing has been asked yet"
            body={empty ?? "Every question and its answer is kept here, also the ones that could not be answered."}
          />
        )
      }
    </LoadedList>
  );
}
