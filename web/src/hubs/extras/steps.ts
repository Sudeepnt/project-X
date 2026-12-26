/**
 * A job on a website is a list of small steps. People say "the box named Email" and "the button that says Sign in";
 * the browser needs an exact description of the spot. This file turns one into the other, both ways.
 */
import type { Step } from "./types";

export type Spot = "named" | "password" | "says" | "next" | "exact";
export interface DraftStep {
  key: number;
  do: string;
  /** How the spot on the page is described, and the words for it. */
  spot: Spot;
  words: string;
  /** What to type, choose, look for, or the page to open. */
  value: string;
  /** Type a stored sign-in detail instead of `value`. */
  secret: "" | "username" | "password";
  /** The name for what is written down or pictured. */
  as: string;
}

export const DOES: [string, string][] = [
  ["goto", "Open a page"],
  ["fill", "Fill in a box"],
  ["click", "Press something"],
  ["select", "Choose from a list"],
  ["wait", "Wait until something shows"],
  ["read", "Write down what it says"],
  ["screenshot", "Take a picture of the page"],
  ["expect", "Check that the page says"],
];
export const SPOTS: Record<string, [Spot, string][]> = {
  fill: [
    ["named", "The box named"],
    ["password", "The password box"],
    ["exact", "An exact description"],
  ],
  select: [
    ["named", "The list named"],
    ["exact", "An exact description"],
  ],
  click: [
    ["says", "The button or link that says"],
    ["exact", "An exact description"],
  ],
  wait: [
    ["says", "The words"],
    ["exact", "An exact description"],
  ],
  read: [
    ["next", "What is written next to"],
    ["exact", "An exact description"],
  ],
};
const PASSWORD = 'input[type="password"]';
/** Words inside a description are put between quotes, whichever kind they don't hold themselves. */
const quoted = (s: string) => (s.includes('"') ? `'${s.replace(/'/g, "’")}'` : `"${s}"`);

export function selectorOf(spot: Spot, words: string): string {
  const w = words.trim();
  if (spot === "exact") return w;
  if (spot === "password") return PASSWORD;
  const q = quoted(w);
  if (spot === "says") return `text=${q}`;
  if (spot === "next") return `xpath=(//*[contains(normalize-space(text()),${q})]/..)[last()]`;
  // A box can carry its name in a label that points at it, a label around it, a grey hint inside it, or unseen.
  const label = `//label[contains(normalize-space(.),${q})]`;
  return `xpath=//*[@id=${label}/@for] | ${label}//*[self::input or self::select or self::textarea] | //*[@placeholder=${q}] | //*[@aria-label=${q}]`;
}
export function spotOf(selector: string): { spot: Spot; words: string } {
  if (selector === PASSWORD) return { spot: "password", words: "" };
  const inside = (re: RegExp) => {
    const m = selector.match(re);
    return m ? (m[2] ?? "") : null;
  };
  const named = inside(/^xpath=\/\/\*\[@id=\/\/label\[contains\(normalize-space\(\.\),(["'])(.*?)\1\)\]/);
  if (named !== null) return { spot: "named", words: named };
  const next = inside(/^xpath=\(\/\/\*\[contains\(normalize-space\(text\(\)\),(["'])(.*?)\1\)\]\/\.\.\)\[last\(\)\]$/);
  if (next !== null) return { spot: "next", words: next };
  const says = inside(/^text=(["'])(.*)\1$/);
  if (says !== null) return { spot: "says", words: says };
  return { spot: "exact", words: selector };
}

/** Where on the page, in words. Something only a program understands is said to be exactly that. */
function where(s: Step): string {
  const { spot, words } = spotOf(s.selector ?? "");
  if (spot === "password") return "the password box";
  if (spot === "named") return `“${words}”`;
  if (spot === "says") return `“${words}”`;
  if (spot === "next") return `what is written next to “${words}”`;
  return `the spot ${words}`;
}
const SECRETS: Record<string, string> = { username: "the stored user name", password: "the stored password" };

/** One step as a sentence, for the person deciding whether it may run. */
export function stepSentence(s: Step): string {
  if (s.do === "goto") return `Open ${s.url ?? "a page"}`;
  if (s.do === "fill")
    return s.secret
      ? `Fill in ${where(s)} with ${SECRETS[s.secret] ?? "a stored sign-in detail"}`
      : `Fill in ${where(s)} with “${s.value ?? ""}”`;
  if (s.do === "select") return `Choose “${s.value ?? "a stored detail"}” from ${where(s)}`;
  if (s.do === "click") return `Press ${where(s)}`;
  if (s.do === "wait") return `Wait until ${where(s)} shows`;
  if (s.do === "read") return `Write down ${where(s)}, as “${s.as ?? ""}”`;
  if (s.do === "screenshot") return `Take a picture of the page, called “${s.as ?? ""}”`;
  if (s.do === "expect") return `Check that the page says “${s.text ?? ""}”`;
  return s.do;
}

let last = 0;
export const blankStep = (patch: Partial<DraftStep> = {}): DraftStep => {
  last += 1;
  return { key: last, do: "click", spot: "says", words: "", value: "", secret: "", as: "", ...patch };
};
export const draftOf = (s: Step): DraftStep => {
  const { spot, words } = s.selector ? spotOf(s.selector) : { spot: "says" as Spot, words: "" };
  return blankStep({
    do: s.do,
    spot,
    words,
    value: s.url ?? s.text ?? s.value ?? "",
    secret: s.secret === "username" || s.secret === "password" ? s.secret : "",
    as: s.as ?? "",
  });
};

/** "power.example.com/bills" is a page too: people leave the beginning out. */
export const fullUrl = (typed: string): string => {
  const t = typed.trim();
  return !t || /^[a-z]+:\/\//i.test(t) ? t.replace(/^http:/i, "https:") : `https://${t}`;
};
export const hostOf = (url: string): string => {
  try {
    return new URL(fullUrl(url)).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
};

/** What is missing in a step, or null when it can be used. */
export function stepProblem(d: DraftStep): string | null {
  if (d.do === "goto") return hostOf(d.value).includes(".") ? null : "Write the page's address.";
  if (d.do === "expect") return d.value.trim() ? null : "Write the words the page must show.";
  if (d.do === "screenshot") return d.as.trim() ? null : "Give the picture a name.";
  if (d.spot !== "password" && !d.words.trim()) return "Say where on the page.";
  if ((d.do === "fill" || d.do === "select") && !d.secret && !d.value.trim()) return "Say what to put there.";
  if (d.do === "read" && !d.as.trim()) return "Give what is written down a name.";
  return null;
}
export function toStep(d: DraftStep): Step {
  if (d.do === "goto") return { do: d.do, url: fullUrl(d.value) };
  if (d.do === "expect") return { do: d.do, text: d.value.trim() };
  if (d.do === "screenshot") return { do: d.do, as: d.as.trim() };
  const at = { do: d.do, selector: selectorOf(d.spot, d.words) };
  if (d.do === "fill" || d.do === "select") return d.secret ? { ...at, secret: d.secret } : { ...at, value: d.value };
  if (d.do === "read") return { ...at, as: d.as.trim() };
  return at;
}
