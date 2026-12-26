import { formatMoney, sentence } from "@/lib/format";
import type { Case, Listing, Manifest, Trigger, Version } from "./types";

export const MARKET = "/api/v1/marketplace";
export const ME = `${MARKET}/partners/me`;

export const STATUS: Record<string, { word: string; tone: "neutral" | "accent" | "good" | "warning" }> = {
  draft: { word: "Draft", tone: "neutral" },
  in_review: { word: "We are reading it", tone: "accent" },
  approved: { word: "Approved", tone: "good" },
  rejected: { word: "Sent back to you", tone: "warning" },
};
export const statusWord = (v: Version) => STATUS[v.status] ?? { word: sentence(v.status), tone: "neutral" as const };

const EXPERT: Record<string, string> = {
  tax: "A tax expert",
  payroll: "A payroll expert",
  legal: "A lawyer",
  accounting: "An accountant",
};
export const expertWord = (k: string): string => EXPERT[k] ?? sentence(k);

export const spaced = (key: string): string => key.replace(/_/g, " ");
/** The server's own list still says "pack" in a few places; partners read "skill" everywhere. */
export const plain = (text: string): string =>
  text.replace(/\bmarketplace pack\b/g, "partner's skill").replace(/\bpack\b/g, "skill");

export const priceWord = (l: Pick<Listing, "price_minor" | "currency">): string =>
  l.price_minor ? `${formatMoney(l.price_minor, l.currency)} a month` : "Free";

export function empty(slug: string): Manifest {
  return {
    key: `${slug}.`,
    title: "",
    description: "",
    module: "",
    loop: "",
    playbook: [],
    tools: [],
    graded_by: "",
    proofs: [],
    triggers: [],
    country: null,
    handshake: null,
    compliance_rules: [],
    tests: [],
  };
}

/** A name the server accepts after the partner's own: lowercase letters, digits and dashes. */
export function keyFrom(slug: string, title: string): string {
  const name = title
    .normalize("NFKD")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
  return `${slug}.${name.length >= 3 ? name : `skill-${name || "one"}`}`;
}

export const FIELD = /\{([a-z0-9_]+)\}/g;
const fires = (t: Trigger, event: string, data: Record<string, unknown>) =>
  t.event === event && Object.entries(t.where ?? {}).every(([k, v]) => String(data[k]) === v);

/**
 * Every trigger needs a test that sets it off. Ones the partner wrote are kept while they still hold; for the rest
 * one is written here with made-up details, so nobody has to know what a test looks like.
 */
export function withTests(m: Manifest): Manifest {
  const triggers = m.triggers ?? [];
  const first = (c: Case) => triggers.find((t) => fires(t, c.event, c.data));
  const kept = (m.tests ?? []).filter((c) => (first(c)?.propose.action ?? null) === c.expect);
  const made: Case[] = triggers
    .filter((t) => !kept.some((c) => fires(t, c.event, c.data)))
    .map((t) => {
      const used = [t.propose.title, ...Object.values(t.propose.payload ?? {})].join(" ").matchAll(FIELD);
      const data = { ...Object.fromEntries([...used].map((f) => [f[1] as string, "example"])), ...t.where };
      return { event: t.event, data, expect: first({ event: t.event, data, expect: null })?.propose.action ?? null };
    });
  const tidy = (list: string[] | undefined) => (list ?? []).map((s) => s.trim()).filter(Boolean);
  return { ...m, playbook: tidy(m.playbook), tools: tidy(m.tools), tests: [...kept, ...made] };
}

// Two names the list uses for a part of a department.
const AREA: Record<string, string> = { success: "ops", admin: "legal" };
/** The department an event or an action belongs to, from the first part of its name. */
export const area = (key: string): string => {
  const first = key.split(".")[0] ?? "";
  return AREA[first] ?? first;
};

const PART: Record<string, string> = {
  key: "Its key has to start with your own name and a dot, in small letters.",
  title: "Give it a name of three letters or more.",
  description: "What it does for a business: keep it under 4,000 letters.",
  module: "Choose a department.",
  loop: "Choose which run of work it helps.",
  playbook: "Its steps: write three or more, 12 at most.",
  graded_by: "Say how to tell it does well.",
  proofs: "Choose what shows that the work is done.",
  country: "Choose the country from the list.",
};
const PIECE: Record<string, string> = {
  event: "choose what happens",
  action: "choose what it suggests",
  title: "write the words the owner reads",
  why_now: "keep “why now” under 300 letters",
};

/** What the server's check says, in the words the form uses. Anything it doesn't know is shown as it came. */
export function problemWord(text: string): string {
  const [, part = "", rest = ""] = text.match(/^([a-z_]+)((?:\.[\w-]+)*): /) ?? [];
  if (part === "triggers" || part === "compliance_rules") {
    const [, n, ...path] = rest.split(".");
    const last = path.at(-1) ?? "";
    const where = part === "triggers" ? "When it acts" : "Dates";
    return `${where}, number ${Number(n) + 1}: ${PIECE[last] ?? `look at “${spaced(last)}”`}.`;
  }
  if (PART[part]) return PART[part];
  if (/^module “/.test(text)) return PART.module as string;
  if (/^loop “/.test(text)) return PART.loop as string;
  if (/^each playbook step/.test(text)) return "Its steps: each has to be a whole sentence, not a word.";
  if (/^(trigger|proof) event “”/.test(text)) return "Choose what happens, for each one you added.";
  if (/^action “”/.test(text)) return "Choose what it suggests, for each one you added.";
  if (/needs triggers or compliance rules/.test(text)) return "Say when it acts, or, for one country, add a date.";
  if (/^a country pack names/.test(text)) return "For this country: choose who can take over.";
  const plainText = plain(text);
  return plainText.charAt(0).toUpperCase() + plainText.slice(1) + (/[.!?]$/.test(plainText) ? "" : ".");
}

/** "2026-12" as "December 2026". */
export const monthWord = (period: string): string =>
  new Date(`${period}-15T12:00:00Z`).toLocaleDateString(undefined, { month: "long", year: "numeric" });
