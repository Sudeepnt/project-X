/** Plain words for what the server sends as short keys. Anything unknown is shown as its own words. */
import { sentence } from "@/lib/format";

type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}

const TRUST: Record<string, Word> = {
  high: { label: "Trust this", tone: "good" },
  medium: { label: "A fair guide", tone: "accent" },
  low: { label: "A rough guide", tone: "warning" },
  none: { label: "Not enough yet", tone: "neutral" },
};
export const trustWord = (key: string | undefined): Word | null =>
  key ? (TRUST[key] ?? { label: sentence(key), tone: "neutral" }) : null;

const STATUS: Record<string, Word> = {
  queued: { label: "Waiting to start", tone: "neutral" },
  running: { label: "Working it out", tone: "accent" },
  answered: { label: "Answered", tone: "good" },
  needs_more: { label: "Needs one more thing", tone: "warning" },
  cannot: { label: "Can't be simulated yet", tone: "neutral" },
  failed: { label: "Didn't work", tone: "critical" },
};
export const statusWord = (key: string): Word => STATUS[key] ?? { label: sentence(key), tone: "neutral" };

const OUTCOME: Record<string, Word> = {
  held: { label: "Held up", tone: "good" },
  missed: { label: "Did not hold up", tone: "critical" },
  cannot_tell: { label: "Could not be checked", tone: "neutral" },
  open: { label: "Not checked yet", tone: "neutral" },
};
/** How an opinion turned out. An opinion that claimed nothing checkable has no word. */
export const outcomeWord = (key: string | undefined): Word | null =>
  !key || key === "none" ? null : (OUTCOME[key] ?? { label: sentence(key), tone: "neutral" });

const SET_OFF: Record<string, string> = {
  daily: "the daily look at your numbers",
  goal: "a change to your goal",
  campaign: "a campaign starting or stopping",
  asked: "someone asking for a fresh look",
  sales: "a deal won or lost",
  money: "money coming in or a bill",
  people: "someone joining, leaving or being paid",
  contract: "a signed contract",
  work: "a finished piece of work",
  price: "a change to your prices",
  sells: "a change to what you sell",
  outside: "something new outside, or your answer to it",
};
export const setOffBy = (key: string | null | undefined): string | null =>
  key ? (SET_OFF[key] ?? sentence(key).toLowerCase()) : null;

const TYPICAL: Record<string, string> = {
  leads: "New contacts",
  new_subscribers: "New subscribers",
  new_leads: "New leads",
  revenue: "Revenue",
  profit: "Profit",
};
export const typicalWord = (key: string): string => TYPICAL[key] ?? sentence(key);
export const isMoney = (key: string): boolean => key === "revenue" || key === "profit";

/** What came out: the kind of thing, as the server names it. */
const NEWS: Record<string, Word> = {
  release: { label: "New tool", tone: "accent" },
  price: { label: "New price", tone: "accent" },
  rule: { label: "New rule", tone: "warning" },
  news: { label: "News", tone: "neutral" },
};
export const newsWord = (key: string): Word => NEWS[key] ?? { label: sentence(key), tone: "neutral" };

const ANSWER: Record<string, string> = {
  watching: "You keep an eye on it",
  not_us: "Not about you",
  acted: "You changed a price",
};
export const answerWord = (key: string): string => ANSWER[key] ?? sentence(key);

const FRESH: Record<string, Word> = {
  current: { label: "Up to date", tone: "good" },
  old: { label: "Getting old", tone: "warning" },
  none: { label: "Nothing yet", tone: "neutral" },
  broken: { label: "Stopped coming in", tone: "critical" },
};
/** How fresh what the simulation reads is. */
export const freshWord = (key: string): Word => FRESH[key] ?? { label: sentence(key), tone: "neutral" };

/** A share of customers the way people say it. */
export function inWords(share: number): string {
  const known: Record<string, string> = { "0.1": "1 in 10", "0.25": "1 in 4", "0.5": "half" };
  return known[String(share)] ?? `${Math.round(share * 100)}%`;
}
