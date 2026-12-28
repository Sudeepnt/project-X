/** The whole conversation: the box on top, then every exchange, newest first. */
import { ArrowUp, MessagesSquare } from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";
import { AnswerCard } from "@/cockpit/AskBox";
import { type AskAnswer, answerFromTurn, isWhatIf, sendAsk } from "@/cockpit/ask";
import { LoadedList } from "@/components/kit";
import { Button, EmptyState, Spinner } from "@/components/ui";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { cardFor, Found } from "./found";
import { dayName, Go, hubPath, paths, plainMoment, useZone } from "./parts";
import type { FullTurn, Note, Slot } from "./types";

/** Things to try. The ones ending in a space are finished by the person; the others are sent as they are. */
const IDEAS = [
  "What's on my agenda today?",
  "When am I free next week?",
  "Remind me to ",
  "Find the email about ",
  "What if we get 30% more leads?",
];
const MOST = 4000;

/** One exchange on screen: as the server keeps it, or an answer just given that it does not keep here. */
type Item = { id: string; at: string; turn?: FullTurn; answer: AskAnswer };

export function TalkTab({ bid }: { bid: string }) {
  const zone = useZone(bid);
  const boxId = useId();
  const box = useRef<HTMLTextAreaElement>(null);
  const turns = useList<FullTurn>(`${paths(bid).turns}?limit=20`);
  const [text, setText] = useState("");
  const [given, setGiven] = useState<AskAnswer[]>([]);

  const ask = useAction((said: string) => sendAsk(bid, said), {
    // What it did may show anywhere: a reminder, a meeting, a card waiting for a yes.
    invalidate: ["/assistant", "/reminders", "/calendar", "/twin/deadlines", "/decisions", "/cockpit"].map((p) =>
      bpath(bid, p),
    ),
    onSuccess: (a) => {
      setGiven((old) => [{ ...a, at: a.at ?? new Date().toISOString() }, ...old]);
      // The next question may already be half typed: only the one that was sent leaves the box.
      setText((now) => (now.trim() === a.asked.trim() ? "" : now));
      box.current?.focus();
    },
  });
  const send = (said: string) => {
    const clean = said.trim();
    if (clean && !ask.isPending) ask.mutate(clean);
  };
  /** Put words in the box for the person to finish; `at` is where the missing part goes. */
  const draft = (words: string, at = words.length) => {
    setText(words);
    requestAnimationFrame(() => {
      box.current?.focus();
      box.current?.setSelectionRange(at, at);
    });
  };
  const book = (slot: Slot) => {
    const { day, time } = plainMoment(slot.starts_at, zone);
    const start = "Book a call with ";
    draft(`${start} on ${day} at ${time}`, start.length);
  };

  const items = useMemo(() => {
    const kept: Item[] = (turns.rows ?? []).map((t) => ({
      id: t.id,
      at: t.created_at ?? "",
      turn: t,
      answer: answerFromTurn(bid, t as Parameters<typeof answerFromTurn>[1]),
    }));
    const known = new Set(kept.map((k) => k.id));
    const extra: Item[] = given.filter((a) => !known.has(a.id)).map((a) => ({ id: a.id, at: a.at ?? "", answer: a }));
    return [...extra, ...kept].sort((a, b) => b.at.localeCompare(a.at));
  }, [bid, given, turns.rows]);
  // An answer of the assistant's own is on its way into the conversation, with everything it found.
  const arriving = turns.error ? undefined : items.find((i) => !i.turn && !isWhatIf(i.answer.asked));
  const shown = arriving ? items.filter((i) => i !== arriving) : items;
  const fresh = new Set(given.map((a) => a.id));
  const lastSent = items.find((i) => i.turn && fresh.has(i.id));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    send(text);
  };

  return (
    <div className="mx-auto max-w-3xl">
      <form
        onSubmit={submit}
        className="flex items-end gap-2 rounded-xl bg-card p-2 ps-4 shadow-xs ring-1 ring-border focus-within:ring-2 focus-within:ring-ring"
      >
        <label htmlFor={boxId} className="sr-only">
          Ask anything, or say what you want done
        </label>
        <textarea
          id={boxId}
          ref={box}
          value={text}
          rows={text.length > 80 || text.includes("\n") ? 3 : 1}
          maxLength={MOST}
          enterKeyHint="send"
          placeholder="Ask, or say what you want done"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              send(text);
            }
          }}
          className="min-w-0 flex-1 resize-none bg-transparent py-2 text-[16px] leading-6 placeholder:text-muted-foreground focus-visible:outline-none!"
        />
        <Button
          type="submit"
          variant="primary"
          size="icon"
          loading={ask.isPending}
          disabled={!text.trim()}
          aria-label="Send"
          className="shrink-0 rounded-full"
          icon={<ArrowUp className="size-4" />}
        />
      </form>
      <div className="mt-2.5 flex flex-wrap gap-1.5">
        {IDEAS.map((idea) => (
          <button
            key={idea}
            type="button"
            disabled={ask.isPending}
            onClick={() => (idea.endsWith(" ") ? draft(idea) : send(idea))}
            className="rounded-full bg-muted px-3 py-1 text-[13px] text-foreground/80 hover:bg-accent disabled:opacity-50"
          >
            {idea.endsWith(" ") ? `${idea.trim()}…` : idea}
          </button>
        ))}
      </div>

      <div aria-live="polite" className="mt-6">
        {ask.isPending || arriving ? (
          <div className="mb-3 rounded-xl bg-muted px-4 py-3.5 text-sm">
            <p className="text-[13px] break-words text-muted-foreground">
              {ask.isPending ? ask.variables : arriving?.answer.asked}
            </p>
            <p className="mt-1.5 flex items-center gap-2 text-muted-foreground">
              <Spinner className="size-4" /> Working on it. This can take up to a minute.
            </p>
          </div>
        ) : null}
        <LoadedList list={turns}>
          {() =>
            shown.length ? (
              <ol className="space-y-3">
                {shown.map((item, i) => {
                  const day = item.at ? dayName(item.at, zone) : "";
                  const before = shown[i - 1];
                  return (
                    <li key={item.id}>
                      {day && (!before || dayName(before.at, zone) !== day) ? (
                        <h2 className="mt-5 mb-2 text-[13px] font-medium text-muted-foreground">{day}</h2>
                      ) : null}
                      <Exchange bid={bid} zone={zone} item={item} fresh={fresh.has(item.id)} onSlot={book}>
                        {item === lastSent && item.turn ? <Learned bid={bid} turn={item.turn} /> : null}
                      </Exchange>
                    </li>
                  );
                })}
              </ol>
            ) : ask.isPending || arriving ? null : (
              <EmptyState
                icon={<MessagesSquare className="size-6" />}
                title="Nothing asked yet"
                body="Tell it what you need. It can book and move meetings, find free time, remind you, show what is coming up, work out a what-if, and find things in your email and connected apps."
              />
            )
          }
        </LoadedList>
        {turns.hasMore ? (
          <div className="mt-4 text-center">
            <Button variant="ghost" size="sm" loading={turns.loadingMore} onClick={() => turns.more()}>
              Show earlier
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** One white card per exchange; the answer inside it does not draw its own. */
const EXCHANGE = "rounded-xl bg-card shadow-xs ring-1 ring-border [&>div:first-child]:bg-transparent";

function Exchange({
  bid,
  zone,
  item,
  fresh,
  onSlot,
  children,
}: {
  bid: string;
  zone?: string;
  item: Item;
  fresh: boolean;
  onSlot: (slot: Slot) => void;
  children?: ReactNode;
}) {
  const { turn, answer } = item;
  if (!turn) {
    // A what-if is worked out by the simulation, which keeps its own list; here it lasts until the page is left.
    return (
      <div className={EXCHANGE}>
        <AnswerCard bid={bid} answer={answer} />
      </div>
    );
  }
  const notes = (turn.reflections ?? []).filter((r): r is string => !!r);
  const understood = turn.understood && turn.understood !== turn.text ? turn.understood : null;
  return (
    <div className={EXCHANGE}>
      <AnswerCard bid={bid} answer={cardFor(bid, turn, answer, fresh)} />
      <div className="space-y-3 px-4 pb-3.5 empty:hidden">
        <Found bid={bid} zone={zone} turn={turn} onSlot={onSlot} />
        {children}
        {understood || notes.length ? (
          <details className="text-[13px] text-muted-foreground">
            <summary className="cursor-pointer select-none">How it understood this</summary>
            {understood ? <p className="mt-1 break-words">{understood}</p> : null}
            {notes.map((n) => (
              <p key={n} className="mt-1 break-words">
                {n}
              </p>
            ))}
          </details>
        ) : null}
      </div>
    </div>
  );
}

/** What it noted from the message just sent. Learning happens a moment later, so this looks for a short while. */
function Learned({ bid, turn }: { bid: string; turn: FullTurn }) {
  const [looking, setLooking] = useState(true);
  useEffect(() => {
    setLooking(true);
    const stop = setTimeout(() => setLooking(false), 45_000);
    return () => clearTimeout(stop);
  }, []);
  const notes = useApi<{ items: Note[] }>(`${paths(bid).notes}?limit=5`, {
    refetchInterval: looking ? 3000 : undefined,
  });
  const learned = (notes.data?.items ?? []).filter(
    (n) => n.source !== "person" && n.created_at && turn.created_at && n.created_at > turn.created_at,
  );
  if (!learned.length) return null;
  return (
    <p className="rounded-xl bg-muted px-3.5 py-2.5 text-[13px] text-foreground/80">
      It will remember: {learned.map((n) => `“${n.value}”`).join(" ")}{" "}
      <Go to={hubPath(bid, "knows")}>See what it knows</Go>
    </p>
  );
}
