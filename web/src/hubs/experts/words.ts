/** Plain words for what the server sends. Anything it adds later is still shown, in words, with a quiet badge. */
import { sentence } from "@/lib/format";
import type { ExpertRequest, Outgoing } from "./types";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export type Word = [label: string, tone: Tone];

const KIND: Record<string, string> = {
  accounting: "Accountant",
  tax: "Tax adviser",
  payroll: "Payroll specialist",
  legal: "Lawyer",
  hr: "HR adviser",
  design: "Designer",
  web: "Web agency",
  engineering: "Engineer",
  security: "Security specialist",
};
export const kindWord = (kind: string) => KIND[kind] ?? sentence(kind);

/** How much of the work they take on. The number is the server's. */
export const HOW: { tier: number; label: string; say: string; fee: "review" | "managed" | "takeover" }[] = [
  { tier: 1, label: "Check one thing", say: "They read it, correct it and sign it.", fee: "review" },
  { tier: 2, label: "Look after it every month", say: "Everything of this kind goes to them.", fee: "managed" },
  { tier: 3, label: "Do it all for me", say: "They take the whole matter from start to end.", fee: "takeover" },
];
export const howWord = (r: Pick<ExpertRequest, "tier" | "tier_name">) =>
  HOW.find((h) => h.tier === r.tier)?.label ?? sentence(r.tier_name);

export function requestWord(status: string): Word {
  const words: Record<string, Word> = {
    open: ["Looking for someone", "neutral"],
    quoted: ["Price to answer", "warning"],
    accepted: ["They are on it", "accent"],
    signed_off: ["Signed", "good"],
    filed: ["Signed and done", "good"],
    returned: ["Needs you", "warning"],
    ended: ["Ended", "neutral"],
    cancelled: ["Withdrawn", "neutral"],
  };
  return words[status] ?? [sentence(status), "neutral"];
}

/** Why a request exists when nobody pressed "Ask an expert". */
export function triggerSay(trigger: string): string | null {
  if (trigger === "licence") return "Sent by your own rule: this kind of thing needs an expert's signature.";
  if (trigger === "amount") return "Sent by your own rule: the amount is above the line you set.";
  if (trigger === "low_confidence") return "Sent by your own rule: your AI was not sure enough about it.";
  if (trigger === "engagement") return "Put forward and signed by the expert who looks after this for you.";
  return null;
}

const CHARGE: Record<string, string> = {
  desk_review: "Expert check",
  desk_managed: "Expert looking after it, for the month",
  desk_takeover: "Expert doing it all",
  village_fee: "Village deal",
};
export const chargeWord = (kind: string) => CHARGE[kind] ?? sentence(kind);
export function chargeStatus(status: string): Word {
  const words: Record<string, Word> = {
    due: ["On your next bill", "neutral"],
    invoiced: ["Billed", "good"],
    waived: ["Not charged", "neutral"],
  };
  return words[status] ?? [sentence(status), "neutral"];
}

export const PARTNER_KINDS: [value: string, label: string][] = [
  ["supplier", "Supplier"],
  ["partner", "Partner"],
  ["referrer", "Sends you customers"],
  ["investor", "Investor"],
  ["advisor", "Adviser"],
  ["other", "Someone else"],
];
export const partnerWord = (kind: string) => PARTNER_KINDS.find(([k]) => k === kind)?.[1] ?? sentence(kind);

export function meetingWord(status: string, role: string): Word {
  if (status === "proposed") return role === "invited" ? ["Waiting for your yes", "warning"] : ["Asked", "neutral"];
  const words: Record<string, Word> = {
    booked: ["Booked", "good"],
    declined: ["Turned down", "neutral"],
    cancelled: ["Cancelled", "neutral"],
  };
  return words[status] ?? [sentence(status), "neutral"];
}

/** A conversation another business's AI started with yours. */
export function incomingWord(status: string): Word {
  const words: Record<string, Word> = {
    submitted: ["To answer", "accent"],
    working: ["To answer", "accent"],
    "input-required": ["You answered", "good"],
    completed: ["Finished", "neutral"],
    canceled: ["They closed it", "neutral"],
    rejected: ["Closed", "neutral"],
  };
  return words[status] ?? [sentence(status.replace(/-/g, " ")), "neutral"];
}

/** A message your AI sent, or that still waits for a yes. What happened to the yes says more than "draft". */
export function outgoingWord(o: Pick<Outgoing, "status" | "last_decision">): Word {
  if (o.status === "draft") {
    const d = o.last_decision?.status;
    if (d === "rejected") return ["You said no", "neutral"];
    if (d === "expired" || d === "cancelled") return ["Never sent", "neutral"];
    if (d === "failed") return ["Could not be sent", "critical"];
    if (d === "approved" || d === "executing") return ["Being sent", "accent"];
    if (d === "pending") return ["Waiting for your yes", "warning"];
    // Where the AI may only write drafts, a person sends it themselves and ticks it off.
    if (d === "done") return ["You marked it done", "neutral"];
    return ["Not sent", "neutral"];
  }
  const words: Record<string, Word> = {
    submitted: ["Sent", "accent"],
    working: ["They are on it", "accent"],
    "input-required": ["They answered", "good"],
    completed: ["Finished", "good"],
    canceled: ["Closed", "neutral"],
    rejected: ["They said no", "neutral"],
    failed: ["Could not be sent", "critical"],
  };
  return words[o.status] ?? [sentence(o.status.replace(/-/g, " ")), "neutral"];
}

/** "ops.send_purchase_order" → "Send purchase order": a name for something the server names by its key only. */
export const actionWord = (key: string | null | undefined) => (key ? sentence(key.split(".").pop() ?? key) : "Payment");

/** One question on each line, the way people write a list. */
export const lines = (text: string) =>
  text
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
