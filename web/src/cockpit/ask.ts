/**
 * The one place the ask box talks to the server. Today a sentence goes to one of two doors that exist:
 * a what-if goes to the simulation, everything else to the assistant. The day the server has one front
 * door for plain words, `sendAsk` becomes that one call and nothing else on screen changes.
 */
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { bpath } from "@/lib/queries";
import { askAndWait, type Question } from "@/sim";
import { placesIn } from "./places";

export interface AskLink {
  label: string;
  to: string;
}
export interface AskAnswer {
  id: string;
  asked: string;
  /** What it said back, in the server's own words. */
  reply: string;
  /** done: something was done or answered. unsure: it could not, or asked back. */
  outcome: "done" | "unsure";
  /** More lines under the reply (the working of a what-if, a list of what it found). */
  lines: string[];
  /** How far to trust a simulation's answer, as the server names it (high, medium, low, none). */
  trust?: string;
  links: AskLink[];
  at?: string | null;
}

/** One exchange as the assistant stores it. */
export interface Turn {
  id: string;
  text: string;
  status: string;
  reply: string;
  results?: { op?: string; ok?: boolean; say?: string; decision_id?: string | null; items?: unknown[] }[];
  created_at?: string | null;
}
interface TurnAnswer extends Omit<Turn, "id" | "text"> {
  turn_id: string;
}
/** The recent conversation with the assistant. */
export const turnsPath = (bid: string, limit = 6) => bpath(bid, `/assistant/turns?limit=${limit}`);

const WHAT_IF =
  /^\s*(what if|what happens if|what would happen|what are (the|our|my) (odds|chances)|how likely|can we (reach|hit|get|make)|could we (reach|hit|get|make)|will we (reach|hit|make)|should (we|i) |simulate |run (a |the |another )?simulation)/i;
export const isWhatIf = (text: string) => WHAT_IF.test(text);

function placeLinks(bid: string, text: string): AskLink[] {
  return placesIn(text, undefined, 2).map((p) => ({ label: `Open ${p.label}`, to: p.path(bid) }));
}

export function answerFromTurn(bid: string, t: Turn): AskAnswer {
  const results = t.results ?? [];
  const done = t.status === "done" || results.some((r) => r.ok);
  const links: AskLink[] = [];
  for (const r of results) {
    if (r.decision_id) links.push({ label: "Waiting for your yes", to: `/b/${bid}/decisions/${r.decision_id}` });
  }
  links.push(...placeLinks(bid, t.text));
  // When it could not do it, a person can: the way to hand it over is always offered.
  if (!done) links.push({ label: "Give this to a person", to: `/b/${bid}/help` });
  const says = [...new Set(results.map((r) => r.say).filter((s): s is string => !!s && !t.reply.includes(s)))];
  return {
    id: t.id,
    asked: t.text,
    reply: t.reply,
    outcome: done ? "done" : "unsure",
    lines: says,
    links,
    at: t.created_at,
  };
}

/** A what-if's answer: the engine's numbers, or plainly what it needs to know or what is missing. */
export function answerFromQuestion(bid: string, q: Question): AskAnswer {
  const done = q.status === "answered" && !!q.answer?.headline;
  const waiting = q.status === "queued" || q.status === "running";
  return {
    id: q.id,
    asked: q.text,
    reply: done
      ? ((q.answer?.summary || q.answer?.headline) as string)
      : waiting
        ? "It is still working this out. The answer will be under What if, in Asked before."
        : q.reply || "The simulation could not read that. Say what would change, or which target to check.",
    outcome: done ? "done" : "unsure",
    lines: (done ? [q.answer?.compared?.text, ...(q.answer?.lines ?? [])] : (q.missing ?? []))
      .filter((l): l is string => !!l)
      .slice(0, 4),
    trust: done ? q.answer?.trust : undefined,
    links: [
      {
        label: "See the working in What if",
        to: areaPath(bid, "what-if", done ? undefined : waiting ? "history" : undefined),
      },
      ...placeLinks(bid, q.text),
    ],
    at: q.asked_at,
  };
}

/** Send one sentence and get one answer. Errors are thrown with the server's own plain sentence. */
export async function sendAsk(bid: string, text: string): Promise<AskAnswer> {
  const said = text.trim();
  if (isWhatIf(said)) return answerFromQuestion(bid, await askAndWait(bid, said));
  const t = await api.post<TurnAnswer>(bpath(bid, "/assistant/messages"), { text: said });
  return answerFromTurn(bid, { ...t, id: t.turn_id, text: said });
}
