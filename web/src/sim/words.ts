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
