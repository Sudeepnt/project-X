/** What the screens say about a post, and how each platform counts and cuts its words. */
import { BRAND } from "@/lib/brand";
import type { ContentItem, PlatformInfo, PostFile } from "@/lib/types";

type Tone = "neutral" | "accent" | "good" | "warning" | "critical";

/** Where a post stands: the word on its badge, and one line that says what happens next. */
const STATES: Record<string, { word: string; tone: Tone; says: string }> = {
  writing: { word: "Being written", tone: "accent", says: "This takes a moment. It shows here by itself." },
  to_approve: { word: "Waiting for your yes", tone: "warning", says: "It goes out only when you say yes." },
  with_us: {
    word: `With the ${BRAND.name} team`,
    tone: "accent",
    says: "One of our people reviews it for you. It goes out at its time once they say yes.",
  },
  by_hand: {
    word: "You post this one",
    tone: "warning",
    says: "We can't post it for you there. Copy it, post it, then tell us.",
  },
  needs_picture: {
    word: "Needs a picture",
    tone: "warning",
    says: "One of these can't be posted without a picture or a video. Add one below.",
  },
  blocked: {
    word: "Needs a change",
    tone: "critical",
    says: "A check stopped it. Change what is marked below, then check it again.",
  },
  turned_down: { word: "You said no", tone: "neutral", says: "Change it or pick a new time, and we ask you again." },
  missed: {
    word: "Time passed",
    tone: "warning",
    says: "Nobody said yes in time, so it did not go out. Pick a new time.",
  },
  scheduled: { word: "Scheduled", tone: "accent", says: "You said yes. It goes out by itself at its time." },
  unsure: {
    word: "Did it go out?",
    tone: "warning",
    says: "The connection dropped while posting. Look at your account, then tell us below.",
  },
  failed: { word: "Could not go out", tone: "critical", says: "See why below, then try again." },
  published: { word: "Posted", tone: "good", says: "It is out." },
  removed: { word: "Taken down", tone: "neutral", says: "It was out, and it was deleted." },
  archived: { word: "Put away", tone: "neutral", says: "Pick a new time to use it again." },
  draft: { word: "Draft", tone: "neutral", says: "It is not going out. Pick a time, and we ask for your yes." },
};
export const stateOf = (state: string) =>
  STATES[state] ?? { word: state.replace(/_/g, " "), tone: "neutral" as Tone, says: "" };

/** The states where a person has to do something before anything happens. */
export const NEEDS_YOU = new Set(["to_approve", "by_hand", "needs_picture", "blocked", "unsure", "failed"]);
/** The states where the time can still be changed. */
export const CAN_MOVE = new Set([
  ...[
    "to_approve",
    "with_us",
    "by_hand",
    "needs_picture",
    "turned_down",
    "missed",
    "scheduled",
    "failed",
    "archived",
    "draft",
  ],
]);

const POST_STATES: Record<string, { word: string; tone: Tone }> = {
  queued: { word: "Waiting", tone: "accent" },
  publishing: { word: "Going out now", tone: "accent" },
  published: { word: "Posted", tone: "good" },
  failed: { word: "Could not go out", tone: "critical" },
  cancelled: { word: "Stopped", tone: "neutral" },
  deleted: { word: "Taken down", tone: "neutral" },
};
export const postState = (p: { status: string; outcome_unknown?: boolean }) =>
  p.outcome_unknown
    ? { word: "Did it go out?", tone: "warning" as Tone }
    : (POST_STATES[p.status] ?? { word: p.status.replace(/_/g, " "), tone: "neutral" as Tone });

/** Length the way the platform counts it. X counts every link as 23, and emoji and most Asian letters as two. */
export function textLength(platform: string, text: string): number {
  if (platform !== "x") return [...text].length;
  const links = text.match(/https?:\/\/\S+/g) ?? [];
  let n = links.length * 23;
  for (const ch of text.replace(/https?:\/\/\S+/g, "")) {
    const c = ch.codePointAt(0) ?? 0;
    n += c <= 4351 || (c >= 8192 && c <= 8205) || (c >= 8208 && c <= 8223) || (c >= 8242 && c <= 8247) ? 1 : 2;
  }
  return n;
}

/** Platforms where a longer text goes on as replies to itself. */
export const THREADED = new Set(["x", "threads", "bluesky"]);

/** What people see before they tap "more". Roughly: the platforms change it often. */
export const FOLD: Record<string, number> = {
  instagram: 125,
  tiktok: 100,
  facebook: 400,
  linkedin: 210,
  pinterest: 100,
};

/** What to tell someone about their own words on one platform, while they type. Null: nothing to say. */
export function lengthNote(p: Pick<PlatformInfo, "key" | "label" | "text_limit">, text: string): string | null {
  const n = textLength(p.key, text);
  if (n <= p.text_limit) return null;
  if (THREADED.has(p.key))
    return `${p.label}: too long for one post, so it goes out as a thread of about ${Math.ceil(n / p.text_limit)}.`;
  return `${p.label}: ${n - p.text_limit} letters too long.`;
}

const WORDS_ALONE = ["text_post", "channel_post", "discussion_question", "newsletter_blurb", "article"];
/** Words alone are not enough there: we draw a picture from them. */
export const needsPicture = (p: PlatformInfo) => !p.formats.some((f) => WORDS_ALONE.includes(f.key));

/** Whether these files can go on this platform at all. */
export function takesFiles(p: PlatformInfo, files: PostFile[]): boolean {
  const has = (f: string) => p.formats.some((x) => x.key === f);
  if (!needsPicture(p)) return true;
  if (files.some((f) => f.kind === "video")) return has("vertical_video") || has("long_video");
  if (!files.length || files.some((f) => (f.kind ?? "image") === "image"))
    return ["feed_image", "carousel", "photo_post", "pin"].some(has);
  return has("doc_carousel");
}

/** "2026-12-28T09:30" in the person's own clock, for a date and time box. */
export function forBox(when: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${when.getFullYear()}-${pad(when.getMonth() + 1)}-${pad(when.getDate())}T${pad(when.getHours())}:${pad(when.getMinutes())}`;
}

export const platformsOf = (item: ContentItem) => [...new Set((item.variants ?? []).map((v) => v.platform))];
