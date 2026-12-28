/**
 * The one ask box: a person types anything in plain words and gets one answer, with the places it talks
 * about one tap away. The same box sits on the cockpit and in the sheet the menu opens from anywhere.
 */

import { ArrowUp, CornerDownRight, Sparkles } from "lucide-react";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { CardHere } from "@/components/review";
import { Badge, Button, Sheet, Spinner } from "@/components/ui";
import { cn } from "@/lib/cn";
import { sentence, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useAction, useApi } from "@/lib/queries";
import { type AskAnswer, answerFromTurn, sendAsk, type Turn, turnsPath } from "./ask";
import { target } from "./go";

const TRUST: Record<string, { label: string; tone: "good" | "accent" | "warning" | "neutral" }> = {
  high: { label: "Trust this", tone: "good" },
  medium: { label: "A fair guide", tone: "accent" },
  low: { label: "A rough guide", tone: "warning" },
  none: { label: "Not enough yet", tone: "neutral" },
};

/** Things to try. The ones ending in a space are finished by the person; the others are sent as they are. */
const IDEAS = ["What's on my agenda today?", "What if we get 30% more leads?", "Remind me to "];

/**
 * A long answer that is really a list ("Coming up: a; b; c") reads better as one: the words before the
 * colon, then the first few items. Short answers are left exactly as the server wrote them.
 */
export function readable(reply: string, most = 6): { say: string; items: string[]; more: number } {
  const parts = reply.split("; ");
  const cut = reply.indexOf(": ");
  if (reply.length < 200 || parts.length < 3 || cut < 0 || cut > 60) return { say: reply, items: [], more: 0 };
  const all = reply.slice(cut + 2).split("; ");
  return { say: reply.slice(0, cut + 1), items: all.slice(0, most), more: Math.max(0, all.length - most) };
}

export function AnswerCard({ bid, answer, quiet }: { bid: string; answer: AskAnswer; quiet?: boolean }) {
  const trust = answer.trust
    ? (TRUST[answer.trust] ?? { label: sentence(answer.trust), tone: "neutral" as const })
    : null;
  const { say, items, more } = readable(answer.reply, quiet ? 3 : 6);
  const lines = [...items, ...(quiet ? [] : answer.lines)];
  // An earlier answer is a reminder of what was said; the links belong to the answer just given.
  const links = quiet ? [] : answer.links;
  return (
    <div className={cn("rounded-xl bg-muted px-4 py-3.5", quiet && "bg-transparent px-0 py-0")}>
      <p className="flex items-start gap-2 text-[13px] text-muted-foreground">
        <CornerDownRight className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        <span className="min-w-0 break-words">
          <span className="sr-only">You asked: </span>
          {answer.asked}
          {answer.at ? <span className="text-muted-foreground"> · {timeAgo(answer.at)}</span> : null}
        </span>
      </p>
      <p className={cn("mt-1.5 break-words leading-snug", quiet ? "line-clamp-3 text-sm" : "text-[15px]")}>{say}</p>
      {lines.length ? (
        <ul className={cn("mt-2 space-y-1 text-foreground/80", quiet ? "text-[13px]" : "text-[13px]")}>
          {lines.map((l) => (
            <li key={l} className="break-words">
              {l}
            </li>
          ))}
          {more ? <li className="text-muted-foreground">{more === 1 ? "And 1 more." : `And ${more} more.`}</li> : null}
        </ul>
      ) : null}
      {quiet
        ? null
        : answer.cards?.map((id) => (
            <CardHere
              key={id}
              bid={bid}
              id={id}
              className="mt-3"
              otherwise={
                <p className="mt-3 text-[13px]">
                  <Link to={`/b/${bid}/decisions/${id}` as string} className="font-medium text-link hover:underline">
                    See the decision
                  </Link>
                </p>
              }
            />
          ))}
      {trust || links.length ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {trust ? <Badge tone={trust.tone}>{trust.label}</Badge> : null}
          {links.map((l) => (
            <Link
              key={l.to + l.label}
              {...(target(l.to) as { to: string })}
              className="rounded-full bg-card px-3 py-1 text-[13px] font-medium text-link ring-1 ring-border hover:bg-accent"
            >
              {l.label}
            </Link>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function AskBox({
  bid,
  draft,
  autoFocus,
  className,
}: {
  bid: string;
  /** Put this text in the box (a new `n` each time); `send` also sends it at once. */
  draft?: { text: string; n: number; send?: boolean };
  autoFocus?: boolean;
  className?: string;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [answer, setAnswer] = useState<AskAnswer | null>(null);
  const [earlier, setEarlier] = useState(false);
  const turns = useApi<{ items: Turn[] }>(earlier ? turnsPath(bid) : null);
  const ask = useAction((said: string) => sendAsk(bid, said), {
    // What it did may show anywhere: a reminder, a meeting, a card waiting for a yes.
    invalidate: ["/assistant", "/reminders", "/calendar", "/twin/deadlines", "/decisions", "/cockpit"].map((p) =>
      bpath(bid, p),
    ),
    onSuccess: (a) => {
      setAnswer(a);
      setText("");
    },
  });
  const send = (said: string) => {
    const clean = said.trim();
    if (clean.length < 3 || ask.isPending) return;
    ask.mutate(clean);
  };
  const seen = useRef(0);
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs once per new draft, whatever else changed
  useEffect(() => {
    if (!draft || draft.n === seen.current) return;
    seen.current = draft.n;
    setText(draft.text);
    if (draft.send) send(draft.text);
    else input.current?.focus();
  }, [draft?.n]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    send(text);
  };
  const older = (turns.data?.items ?? []).filter((t) => t.id !== answer?.id).slice(0, 5);

  return (
    <section aria-label="Ask" className={className}>
      <form
        onSubmit={submit}
        className="flex items-center gap-2 rounded-xl bg-card p-2 ps-4 shadow-xs ring-1 ring-border focus-within:ring-2 focus-within:ring-ring"
      >
        <Sparkles className="size-[18px] shrink-0 text-link" aria-hidden />
        <label htmlFor={id} className="sr-only">
          Ask anything, or say what you want done
        </label>
        <input
          id={id}
          data-ask
          ref={input}
          autoFocus={autoFocus}
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={2000}
          autoComplete="off"
          enterKeyHint="send"
          placeholder="Ask anything, or say what you want done"
          className="h-10 min-w-0 flex-1 bg-transparent text-[16px] text-ellipsis placeholder:text-muted-foreground focus-visible:outline-none!"
        />
        <Button
          type="submit"
          variant="primary"
          size="icon"
          loading={ask.isPending}
          disabled={text.trim().length < 3}
          aria-label="Ask"
          className="shrink-0 rounded-full"
          icon={<ArrowUp className="size-4" />}
        />
      </form>

      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
        {IDEAS.map((idea) => (
          <button
            key={idea}
            type="button"
            disabled={ask.isPending}
            onClick={() => {
              if (idea.endsWith(" ")) {
                setText(idea);
                input.current?.focus();
              } else {
                setText(idea);
                send(idea);
              }
            }}
            className="rounded-full bg-muted px-3 py-1 text-[13px] text-foreground/80 hover:bg-accent disabled:opacity-50"
          >
            {idea.endsWith(" ") ? `${idea}…` : idea}
          </button>
        ))}
        <button
          type="button"
          aria-expanded={earlier}
          onClick={() => setEarlier((v) => !v)}
          className="ms-auto rounded-full px-3 py-1 text-[13px] text-muted-foreground hover:bg-muted"
        >
          {earlier ? "Hide earlier" : "Earlier"}
        </button>
      </div>

      <div aria-live="polite" className="mt-3 empty:mt-0">
        {ask.isPending ? (
          <p className="flex items-center gap-2 rounded-xl bg-muted px-4 py-3.5 text-sm text-muted-foreground">
            <Spinner className="size-4" /> Working on it
          </p>
        ) : answer ? (
          <AnswerCard bid={bid} answer={answer} />
        ) : null}
      </div>

      {earlier ? (
        <div className="mt-3 rounded-xl px-1">
          {turns.error ? (
            <p className="text-[13px] text-muted-foreground">The earlier conversation could not be loaded.</p>
          ) : !turns.data ? (
            <p className="flex items-center gap-2 text-[13px] text-muted-foreground">
              <Spinner className="size-4" /> Loading
            </p>
          ) : older.length ? (
            <ul className="space-y-3">
              {older.map((t) => (
                <li key={t.id}>
                  <AnswerCard bid={bid} answer={answerFromTurn(bid, t)} quiet />
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-[13px] text-muted-foreground">Nothing asked before this. What you ask is kept here.</p>
          )}
        </div>
      ) : null}
    </section>
  );
}

/** The same box in a sheet, opened from the menu, the phone's bar or search. */
export function AskSheet({
  bid,
  open,
  onOpenChange,
  draft,
  more,
}: {
  bid: string;
  open: boolean;
  onOpenChange: (o: boolean) => void;
  draft?: { text: string; n: number; send?: boolean };
  /** A link to the full page for asking, when the product has one. */
  more?: { label: string; to: string };
}) {
  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title="Ask"
      subtitle="Anything in plain words: a question, a what-if, a reminder, a meeting."
    >
      <AskBox bid={bid} draft={draft} autoFocus />
      {more ? (
        <p className="mt-6 text-[13px]">
          <Link to={more.to as string} onClick={() => onOpenChange(false)} className="font-medium text-link">
            {more.label}
          </Link>
        </p>
      ) : null}
    </Sheet>
  );
}
