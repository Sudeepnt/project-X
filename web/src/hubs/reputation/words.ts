/** Plain words for what the server sends. Anything unknown is still shown, in words, with a quiet badge. */
import { platformLabel } from "@/components/ui";
import { formatNumber, sentence } from "@/lib/format";
import type { Need } from "./types";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}
const w = (label: string, tone: Tone = "neutral"): Word => ({ label, tone });
const look = (words: Record<string, Word>, value: string): Word => words[value] ?? w(sentence(value));

const ANSWER: Record<string, Word> = {
  waiting: w("Answer waits for your yes", "warning"),
  to_paste: w("Answer ready to paste", "accent"),
  by_hand: w("Answer ready to paste", "accent"),
  sending: w("On its way", "accent"),
  failed: w("The answer failed", "critical"),
  answered: w("Answered", "good"),
  unanswered: w("Not answered"),
};
export const answerWord = (v: string) => look(ANSWER, v);

/** Where a decision card stands, when the thing itself has nothing more to say. */
const CARD: Record<string, Word> = {
  pending: w("Waiting for your yes", "warning"),
  approved: w("On its way", "accent"),
  executing: w("On its way", "accent"),
  executed: w("Sent", "good"),
  sent: w("Sent", "good"),
  done: w("Done", "good"),
  by_hand: w("You send this one", "warning"),
  covered: w("They wrote about it", "good"),
  rejected: w("You said no"),
  declined: w("They said no"),
  expired: w("Not answered in time"),
  cancelled: w("Taken back"),
  failed: w("Did not go out", "critical"),
  draft: w("Not sent"),
};
export const cardWord = (v: string) => look(CARD, v);

export const TALK: [string, string][] = [
  ["idea", "Might apply"],
  ["applied", "Applied"],
  ["accepted", "They said yes"],
  ["declined", "They said no"],
  ["given", "Done"],
];
const TALK_TONE: Record<string, Tone> = { applied: "accent", accepted: "good", given: "good" };
export const talkWord = (v: string): Word =>
  w(TALK.find(([k]) => k === v)?.[1] ?? sentence(v), TALK_TONE[v] ?? "neutral");

const EPISODE: Record<string, Word> = {
  planned: w("Planned"),
  recorded: w("Recorded", "accent"),
  published: w("Out now", "good"),
  pulled: w("Taken off"),
};
/** Said yes to, and being put out right now. */
export const onItsWay = (e: { status: string; decision_status?: string | null }): boolean =>
  e.status !== "published" && ["approved", "executing"].includes(e.decision_status ?? "");
export const episodeWord = (e: { status: string; decision_status?: string | null }): Word =>
  e.status === "published"
    ? look(EPISODE, e.status)
    : e.decision_status === "pending"
      ? w("Waiting for your yes", "warning")
      : onItsWay(e)
        ? w("Going out", "accent")
        : look(EPISODE, e.status);

export const eventKind = (v: string): string => ({ webinar: "Online", in_person: "In person" })[v] ?? sentence(v);

/** What set off a complaint alarm, one kind per line. */
export function signalLine(kind: string, n: number): string {
  const one = n === 1;
  if (kind === "reviews") return one ? "1 unhappy review" : `${formatNumber(n)} unhappy reviews`;
  if (kind === "tickets") return one ? "1 unhappy customer question" : `${formatNumber(n)} unhappy customer questions`;
  if (kind === "mentions")
    return one ? "1 unhappy comment or message" : `${formatNumber(n)} unhappy comments or messages`;
  return `${sentence(kind)}: ${formatNumber(n)}`;
}
export const usualDay = (perDay: number): string => {
  if (perDay < 0.5) return "Almost none";
  const n = Math.round(perDay);
  return n === 1 ? "About 1" : `About ${formatNumber(n)}`;
};

const CHECK: Record<string, string> = {
  published_site: "Your website is live",
  page_titles: "Every page has a title of a good length",
  unique_titles: "No two pages share a title",
  descriptions: "Every page has a short description",
  one_main_heading: "The home page has one main heading",
  enough_words: "There is enough to read",
  name_on_site: "Your business name is on the site",
  alt_text: "Pictures are described in words",
  contact_details: "An email or phone number is shown",
  description_set: "Your business is described",
};
export const checkWord = (v: string): string => CHECK[v] ?? sentence(v);

const CATEGORY: Record<string, string> = {
  awareness: "Get known",
  leads: "Find people interested",
  sales: "Win sales",
  partnerships: "Work with others",
  customer_success: "Keep customers happy",
};
export const categoryWord = (v: string): string => CATEGORY[v] ?? sentence(v);

const RUNS: Record<string, string> = {
  ai: "Runs on its own",
  ai_human: "AI prepares, you finish",
  human: "You lead, AI helps",
};
export const runsWord = (v: string): string => RUNS[v] ?? sentence(v);

const MEASURE: Record<string, string> = {
  reach: "People reached",
  followers: "Followers",
  engagement_rate: "How many react",
  new_leads: "New people interested",
  new_subscribers: "New subscribers",
  new_customers: "New customers",
  mql: "People ready to buy",
};
export const measureWord = (v: string): string => MEASURE[v] ?? sentence(v);

export const howOften = (perWeek: number): string => {
  if (perWeek === 1) return "once a week";
  if (perWeek < 1) return "less than once a week";
  return `${formatNumber(perWeek)} times a week`;
};

const ABILITY: Record<string, Word> = {
  ready: w("On", "good"),
  needs_setup: w("Needs setting up", "warning"),
  off: w("Off"),
};
export const abilityWord = (v: string) => look(ABILITY, v);

const CHOICE: Record<string, string> = {
  platform: "Use each platform's own label",
  text: "Say it in the post",
  off: "Don't say it",
};
export const choiceWord = (v: string): string => CHOICE[v] ?? sentence(v);

/** Names of connected things. "smtp" and the like are for machines. */
const TOOL: Record<string, string> = {
  smtp: "your mail server",
  openai_compat: "your AI provider",
  anthropic: "your AI provider",
  meta: "Meta",
  google: "Google",
  paypal: "PayPal",
  zoho_crm: "Zoho",
  hubspot: "HubSpot",
  onedrive: "OneDrive",
};
export const connectedWords = (n: Need): string => n.connected.map((k) => TOOL[k] ?? platformLabel(k)).join(", ");

/** The kinds of picture we can draw ourselves. The server has the last word; this only keeps the list short. */
export const DRAWN = new Set([
  "feed_image",
  "carousel",
  "doc_carousel",
  "pin",
  "story",
  "photo_post",
  "vertical_video",
]);
const VERSION: Record<string, Word> = {
  needs_media: w("Needs a picture", "warning"),
  needs_review: w("Waiting for your yes", "warning"),
  manual: w("You post this one", "accent"),
  ready: w("Ready", "good"),
  scheduled: w("Scheduled", "accent"),
  blocked: w("Stopped by a check", "critical"),
};
export const versionWord = (v: string) => look(VERSION, v);
