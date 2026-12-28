/** One question and what came back: the answer, a question back, or a plain "this can't be simulated yet". */
import { CornerDownRight } from "lucide-react";
import { Badge, Button, ScrollX, Spinner } from "@/components/ui";
import { BRAND } from "@/lib/brand";
import { decimalsOf, formatMoney, formatNumber, formatPercent, timeAgo } from "@/lib/format";
import { stillWorking } from "./data";
import type { Answer, Question } from "./types";
import { isMoney, statusWord, trustWord, typicalWord } from "./words";

/** Who asked, as a whole sentence for each case. */
export function askedBy(q: Question, desk: boolean): string {
  const who = q.asked_by ?? {};
  if (who.you) return "You asked";
  const ours = who.as === "operator" || who.as === "staff";
  if (ours && desk) return who.name ? `${who.name} asked` : "Someone on the team asked";
  if (ours) return who.name ? `${who.name} at ${BRAND.name} asked` : `Someone at ${BRAND.name} asked`;
  return who.name ? `${who.name} asked` : "Someone in the business asked";
}

/** A chance as a percentage, never as a certainty: the futures are a sample, so the ends are "over" and "under". */
function chance(p: number): string {
  if (p >= 0.995) return "Over 99%";
  if (p <= 0.005) return "Under 1%";
  return formatPercent(p, 0);
}

function Compare({ answer }: { answer: Answer }) {
  const rows = Object.entries(answer.compared?.typical ?? {});
  const goals = answer.compared?.goals ?? [];
  if (!rows.length && !goals.length) return null;
  // An estimate has no cents: whole units of the money, like the words above the table.
  const per = 10 ** decimalsOf(answer.currency ?? "USD");
  const say = (k: string, v: number) =>
    isMoney(k) ? formatMoney(Math.round(v / per) * per, answer.currency) : formatNumber(v);
  return (
    <ScrollX label="As now, and with the change">
      <table className="w-full text-sm">
        <thead>
          <tr className="eyebrow text-muted-foreground">
            <th className="pb-1.5 text-start font-normal">Typically</th>
            <th className="pb-1.5 ps-3 text-end font-normal">As now</th>
            <th className="pb-1.5 ps-3 text-end font-normal">With the change</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([k, v]) => (
            <tr key={k} className="border-t border-border">
              <td className="py-2">{typicalWord(k)}</td>
              <td className="tabular py-2 ps-3 text-end text-muted-foreground">{say(k, v.before)}</td>
              <td className="tabular py-2 ps-3 text-end font-medium">{say(k, v.after)}</td>
            </tr>
          ))}
          {goals.map((g) => (
            <tr key={g.kind + g.label} className="border-t border-border">
              <td className="py-2">Chance of “{g.label || typicalWord(g.kind)}”</td>
              <td className="tabular py-2 ps-3 text-end text-muted-foreground">{chance(g.before)}</td>
              <td className="tabular py-2 ps-3 text-end font-medium">{chance(g.after)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollX>
  );
}

function List({ title, items }: { title: string; items: string[] | undefined }) {
  if (!items?.length) return null;
  return (
    <div>
      <p className="text-xs font-medium text-muted-foreground">{title}</p>
      <ul className="mt-1 list-disc space-y-1 ps-5 text-[13px] text-foreground/80">
        {items.map((x) => (
          <li key={x} className="break-words">
            {x}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Answered({ q }: { q: Question }) {
  const a = q.answer ?? {};
  const trust = trustWord(a.trust);
  return (
    <div className="space-y-4">
      {a.summary ? <p className="text-sm leading-snug text-foreground/80">{a.summary}</p> : null}
      <p className="break-words text-[17px] leading-snug tracking-[-0.01em]">{a.headline}</p>
      <Compare answer={a} />
      {a.lines?.length ? (
        <ul className="space-y-1.5 text-sm text-foreground/80">
          {a.lines.map((l) => (
            <li key={l} className="break-words">
              {l}
            </li>
          ))}
        </ul>
      ) : null}
      {trust ? (
        <div>
          <Badge tone={trust.tone}>{trust.label}</Badge>
          {a.trust_reasons?.length ? (
            <ul className="mt-2 space-y-1 text-[13px] text-muted-foreground">
              {a.trust_reasons.map((r) => (
                <li key={r} className="break-words">
                  {r}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
      <List title="It rests on these guesses" items={a.assumed} />
      {q.understood ? <p className="break-words text-[13px] text-muted-foreground">{q.understood}</p> : null}
      {a.label ? <p className="text-xs text-muted-foreground">{a.label}</p> : null}
    </div>
  );
}

/** Guesses a person can put on something the records say nothing about: a new sign, a festival, a rival. */
const GUESSES = [
  { label: "A few more leads", say: "10% more leads" },
  { label: "Many more leads", say: "50% more leads" },
  { label: "Fewer leads", say: "20% fewer leads" },
];

/** Anything can be tried, as long as someone says what they think it would do: the rest is worked out. */
function YourGuess({ text, onAsk }: { text: string; onAsk: (text: string) => void }) {
  const base = text.trim().replace(/[?.!\s]+$/, "");
  return (
    <div>
      <p className="text-sm font-medium">What do you think it would do?</p>
      <p className="text-[13px] text-foreground/80">
        Your records can't say, but you can guess, and see where that leads. For another guess, add it to your question.
      </p>
      <div className="mt-2 flex flex-wrap gap-2">
        {GUESSES.map((g) => (
          <Button key={g.say} size="sm" onClick={() => onAsk(`${base}, if it brings ${g.say}?`)}>
            {g.label} ({g.say.split(" ")[0]})
          </Button>
        ))}
      </div>
    </div>
  );
}

/**
 * The body of one question, whatever state it is in. `onAgain` puts the words back in the box (to add the
 * missing number, or to try again).
 */
export function AnswerBody({
  q,
  onAgain,
  onAsk,
  bare,
}: {
  q: Question;
  onAgain?: (text: string) => void;
  /** Ask these words now. */
  onAsk?: (text: string) => void;
  /** The status is already shown beside the question (a row in a list). */
  bare?: boolean;
}) {
  if (stillWorking(q))
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Spinner className="size-4" />
        Running ten thousand possible futures from the records…
      </p>
    );
  if (q.status === "queued" || q.status === "running")
    return (
      <p className="text-sm text-foreground/80">
        This is taking longer than usual. It will show under “Asked before” when it is done; nothing is lost.
      </p>
    );
  if (q.status === "answered") return <Answered q={q} />;
  const word = statusWord(q.status);
  // Nothing in the words is something the records measure: the person can put a guess on it.
  if (q.status === "cannot" && !q.understood && !q.by_button && onAsk) return <YourGuess text={q.text} onAsk={onAsk} />;
  const again =
    onAgain && !q.by_button && (q.status === "needs_more" || q.status === "failed") ? (
      <Button size="sm" onClick={() => onAgain(q.text)}>
        {q.status === "needs_more" ? "Add it to my question" : "Ask again"}
      </Button>
    ) : null;
  return (
    <div className="space-y-3">
      {bare ? null : <Badge tone={word.tone}>{word.label}</Badge>}
      <p className="break-words text-[15px] leading-snug">{q.reply || "There is no answer for this one."}</p>
      <List title={q.status === "cannot" ? "What would have to be on record" : "What is missing"} items={q.missing} />
      {again}
    </div>
  );
}

/** A question with its answer under it, as a block. */
export function AnswerCard({
  q,
  desk,
  onAgain,
  onAsk,
}: {
  q: Question;
  desk: boolean;
  onAgain?: (text: string) => void;
  onAsk?: (text: string) => void;
}) {
  return (
    <div aria-live="polite" className="rounded-xl bg-muted px-4 py-4">
      <p className="mb-3 flex items-start gap-2 text-[13px] text-muted-foreground">
        <CornerDownRight className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        <span className="min-w-0 break-words">
          {askedBy(q, desk)}: <span className="text-foreground/80">{q.text}</span>
          {q.asked_at ? <span className="text-muted-foreground"> · {timeAgo(q.asked_at)}</span> : null}
        </span>
      </p>
      <AnswerBody q={q} onAgain={onAgain} onAsk={onAsk} />
    </div>
  );
}
