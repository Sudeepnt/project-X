/**
 * Reading and asking, for every surface. A `Place` says whose business it is and who is looking: someone in
 * the business (`clientPlace`) or one of our own people at the desk (`deskPlace`). The same hooks and the
 * same components then work in the cockpit, on the What if page and on the desk.
 */
import { useState } from "react";
import { api } from "@/lib/api";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import type { Idea, Opinion, Opinions, Question } from "./types";

export interface Place {
  bid: string;
  /** One of our own people asking about a client business. */
  desk: boolean;
  /** Where this surface is, as the server records it with each question. */
  surface: string;
  opinions: string;
  questions: string;
  ideas: string | null;
  earlier: string | null;
  look: string | null;
  /** What came out in the world about what this business sells, and what is watched for it. */
  world: string;
  /** What the simulation reads from each department. At the desk it comes with `world`. */
  knows: string | null;
}

export function clientPlace(bid: string, surface = "what_if"): Place {
  const base = bpath(bid, "/strategy/engine");
  return {
    bid,
    desk: false,
    surface,
    opinions: `${base}/opinions`,
    questions: `${base}/questions`,
    ideas: `${base}/what-ifs`,
    earlier: `${base}/opinions/earlier`,
    look: `${base}/opinions/look`,
    world: bpath(bid, "/strategy/world"),
    knows: bpath(bid, "/strategy/world/knows"),
  };
}

export function deskPlace(bid: string): Place {
  const base = `/api/v1/bench/what-if/${bid}`;
  return {
    bid,
    desk: true,
    surface: "desk",
    opinions: base,
    questions: `${base}/questions`,
    ideas: null,
    earlier: null,
    look: null,
    world: `/api/v1/bench/world/businesses/${bid}`,
    knows: null,
  };
}

/** What the simulation thinks today. At the desk the same answer also carries the business and the ideas. */
export function useOpinions(place: Place | null) {
  return useApi<Opinions & { business?: { name: string; currency: string }; can_ask?: Idea[] }>(
    place ? place.opinions : null,
  );
}

export function useIdeas(place: Place) {
  return useApi<{ items: Idea[] }>(place.ideas);
}

const WAITING = new Set(["queued", "running"]);
export const stillWorking = (q: Question | undefined | null) => !!q && WAITING.has(q.status) && !q.slow;

/** One question, read again every second or so until its answer is there. */
export function useQuestion(place: Place, id: string | null | undefined) {
  const [settled, setSettled] = useState<string | null>(null);
  const q = useApi<Question>(id ? `${place.questions}/${id}` : null, {
    refetchInterval: id && settled !== id ? 1200 : undefined,
  });
  if (id && q.data && q.data.id === id && !stillWorking(q.data) && settled !== id) setSettled(id);
  return q;
}

/** Questions and answers, newest first, a page at a time. */
export function useQuestions(place: Place) {
  return useList<Question>(`${place.questions}?limit=20`);
}

export function useEarlierOpinions(place: Place) {
  return useList<Opinion>(place.earlier);
}

export interface Asking {
  text?: string;
  what?: Record<string, unknown>;
}

/** Step one of asking: the question is stored and queued. Read it with `useQuestion` until it is done. */
export function useAsk(place: Place, onAsked: (q: Question) => void) {
  return useAction((a: Asking) => api.post<Question>(place.questions, { ...a, surface: place.surface }), {
    invalidate: [place.questions],
    onSuccess: onAsked,
  });
}

/** Ask for a fresh look at the numbers now. It still stops early when nothing has changed. */
export function useLookAgain(place: Place) {
  return useAction(() => api.post<{ status: string }>(place.look as string), {
    success: (r) =>
      r.status === "already_queued"
        ? "A fresh look was already asked for a few minutes ago"
        : "Looking at your numbers again",
  });
}

/**
 * For a caller that wants one promise instead of a hook (a box that sends many kinds of sentence): ask, then
 * read until the answer is there. After about three quarters of a minute it gives back the question as it
 * stands, still `queued` or `running`; the answer is then found under "Asked before".
 */
export async function askAndWait(bid: string, text: string, surface = "cockpit", waitMs = 45_000): Promise<Question> {
  const place = clientPlace(bid, surface);
  let q = await api.post<Question>(place.questions, { text, surface });
  const until = Date.now() + waitMs;
  while (WAITING.has(q.status) && Date.now() < until) {
    await new Promise((done) => setTimeout(done, 1000));
    q = await api.get<Question>(`${place.questions}/${q.id}`);
  }
  return q;
}
