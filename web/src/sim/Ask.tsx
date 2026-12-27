/**
 * The box where anyone asks the simulation a what-if, and the answer under it. Asking is two steps: the
 * question is stored and queued, then read again until its answer is there, so nothing waits on a long request.
 */
import { ArrowUp, Telescope } from "lucide-react";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { AnswerCard } from "./Answer";
import { type Asking, clientPlace, type Place, useAsk, useIdeas, useQuestion } from "./data";
import type { Idea } from "./types";

/** A handful of the things that can be asked, as questions to tap. The list comes from the server. */
function Ideas({ ideas, onPick }: { ideas: Idea[]; onPick: (text: string) => void }) {
  if (!ideas.length) return null;
  return (
    <ul className="mt-2.5 flex flex-wrap gap-1.5" aria-label="Things you can ask">
      {ideas.slice(0, 5).map((i) => (
        <li key={i.key}>
          <button
            type="button"
            onClick={() => onPick(i.example)}
            className="rounded-full bg-muted px-3 py-1.5 text-start text-[13px] text-foreground/80 hover:bg-accent hover:text-foreground"
          >
            {i.example}
          </button>
        </li>
      ))}
    </ul>
  );
}

export interface AskPanelProps {
  place: Place;
  /** The question on show (its id). Kept by the caller, so a page can hold it in its address. */
  open: string | null;
  onOpen: (id: string | null) => void;
  /** Ideas to offer when the place has no list of its own (the desk gets them with the business). */
  ideas?: Idea[];
  /** Put these words in the box, or ask exact settings at once (a new `n` each time). */
  send?: { n: number; text?: string; ask?: Asking };
  placeholder?: string;
  note?: string;
}

export function AskPanel({ place, open, onOpen, ideas, send, placeholder, note }: AskPanelProps) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const own = useIdeas(place);
  const question = useQuestion(place, open);
  const ask = useAsk(place, (q) => {
    setText("");
    onOpen(q.id);
  });
  const put = (a: Asking) => {
    if (ask.isPending) return;
    if (!a.what && (a.text ?? "").trim().length < 3) return;
    ask.mutate(a);
  };
  const seen = useRef(0);
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs once per new thing to send, whatever else changed
  useEffect(() => {
    if (!send || send.n === seen.current) return;
    seen.current = send.n;
    if (send.ask) put(send.ask);
    else if (send.text !== undefined) {
      setText(send.text);
      input.current?.focus();
    }
  }, [send?.n]);
  const again = (words: string) => {
    setText(words);
    input.current?.focus();
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    put({ text: text.trim() });
  };
  return (
    <section aria-label="Ask the simulation">
      <form
        onSubmit={submit}
        className="flex items-center gap-2 rounded-xl bg-card p-2 ps-4 shadow-xs ring-1 ring-border focus-within:ring-2 focus-within:ring-ring"
      >
        <Telescope className="size-[18px] shrink-0 text-link" aria-hidden />
        <label htmlFor={id} className="sr-only">
          Ask a what-if
        </label>
        <input
          id={id}
          ref={input}
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={2000}
          autoComplete="off"
          enterKeyHint="send"
          placeholder={placeholder ?? "Ask a what-if in your own words"}
          className="h-10 min-w-0 flex-1 bg-transparent text-[16px] placeholder:text-muted-foreground focus-visible:outline-none!"
        />
        <Button
          type="submit"
          variant="primary"
          size="icon"
          aria-label="Ask the simulation"
          loading={ask.isPending}
          disabled={text.trim().length < 3}
          icon={<ArrowUp className="size-4" />}
        />
      </form>
      {note ? <p className="mt-2 text-xs text-muted-foreground">{note}</p> : null}
      <Ideas ideas={ideas ?? own.data?.items ?? []} onPick={(example) => put({ text: example })} />
      {open && question.data ? (
        <div className="mt-4">
          <AnswerCard q={question.data} desk={place.desk} onAgain={again} onAsk={(words) => put({ text: words })} />
        </div>
      ) : open && question.error ? (
        <p className="mt-4 text-sm text-muted-foreground">
          That question could not be opened. It may belong to someone else in the business.
        </p>
      ) : null}
    </section>
  );
}

/**
 * Ready for the cockpit: the ask box and the answer to what was just asked, for one business.
 * `<SimAsk bid={bid} />`
 */
export function SimAsk({ bid }: { bid: string }) {
  const [open, setOpen] = useState<string | null>(null);
  return <AskPanel place={clientPlace(bid, "cockpit")} open={open} onOpen={setOpen} />;
}
