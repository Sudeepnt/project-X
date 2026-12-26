/** Plain words for what the server sends. A word it doesn't know yet still reads as words. */
import { sentence } from "@/lib/format";
import type { Import, Run, Tool } from "./types";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}
const say = (label: string, tone: Tone = "neutral"): Word => ({ label, tone });

/* ------------------------------------------------------------------ connections */

export const CATEGORIES: [string, string][] = [
  ["payments", "Getting paid"],
  ["email", "Sending email"],
  ["ai", "The AI itself"],
  ["calendar", "Calendar"],
  ["messaging", "Messages"],
];

/** What a connection may see and do, said before a key is given. By kind, because every tool of a kind does the same. */
export const REACH: Record<string, { sees: string[]; does: string[]; never: string }> = {
  payments: {
    sees: ["Payments made for your invoices and orders", "Whether a payment went through, failed or was given back"],
    does: [
      "Makes a page where a customer can pay an invoice or an order",
      "Gives money back to a customer, only after you say yes to that refund",
    ],
    never: "It never pays anyone else from your account.",
  },
  email: {
    sees: ["Nothing. It can't open or read your mailbox"],
    does: ["Sends invoices, replies and reminders under your own name and address"],
    never: "Letters to customers still follow your approval rules.",
  },
  ai: {
    sees: ["What the AI needs for a job: your texts, records and questions are sent to that account"],
    does: ["Does the writing and thinking behind jobs, and the cost goes to that account"],
    never: "It can't act by itself: every action still follows your approval rules.",
  },
};
export const reachOf = (category: string) =>
  REACH[category] ?? {
    sees: ["What that tool holds about your business"],
    does: ["What its description says"],
    never: "Anything that can't be undone still waits for your yes.",
  };

export function toolWord(t: Tool): Word {
  if (t.mode === "off") return say("Not connected");
  if (t.last_error) return say("Needs a look", "critical");
  if (t.status === "pending") return say("Sign-up not finished", "warning");
  if (t.mode === "platform") return say("Uses ours", "good");
  if (t.status === "ok") return say("Connected", "good");
  return say("Not checked yet", "warning");
}

/* ------------------------------------------------------------------ jobs on websites */

const HALF_HOUR = 30 * 60 * 1000;
export function runWord(r: Run): Word {
  const said = r.decision_status;
  if (r.status === "waiting") {
    if (r.decision_kind === "manual_task") {
      if (said === "pending") return say("Yours to do", "warning");
      if (said === "done" || said === "approved") return say("You did it yourself", "good");
    }
    if (said === "rejected" || said === "cancelled") return say("Turned down");
    if (said === "expired") return say("Nobody answered in time");
    if (said === "pending") return say("Waiting for your yes", "warning");
    if (said === "failed") return say("It couldn't start", "critical");
    return say("About to start", "accent");
  }
  if (r.status === "running")
    return r.started_at && Date.now() - new Date(r.started_at).getTime() > HALF_HOUR
      ? say("Stopped without finishing", "critical")
      : say("Going on now", "accent");
  if (r.status === "done") return say("Done", "good");
  if (r.status === "failed") return say("Didn't work", "critical");
  if (r.status === "blocked") return say("Your rules don't allow it", "warning");
  if (r.status === "shadow") return say("Only practised, not done");
  return say(sentence(r.status));
}
/** Still on its way, so the screen looks again by itself. */
export const runMoving = (r: Run): boolean => ["Going on now", "About to start"].includes(runWord(r).label);

/* ------------------------------------------------------------------ extra skills */

const DEPARTMENTS: Record<string, string> = {
  gtm: "Marketing",
  sales: "Sales",
  finance: "Money",
  ops: "Work for customers",
  people: "Team",
  legal: "Contracts",
  product: "What you sell",
  strategy: "Plans",
  network: "Partners",
  admin: "Office",
  brand: "Your brand",
  compliance: "Rules to follow",
};
export const departmentWord = (d: string): string => DEPARTMENTS[d] ?? sentence(d);

/** How far an action can ever go, whatever is set later. */
export const mostWord = (most: string): string =>
  ({
    never: "It is not allowed to do this here.",
    draft: "It only prepares this. You do it yourself.",
    ask_first: "It always asks you first.",
    run_and_tell: "It asks you first, unless you later let it act and tell you.",
    run: "It asks you first, unless you later let it act by itself.",
  })[most] ?? "It follows your approval rules.";

/* ------------------------------------------------------------------ moving in */

export const importWord = (i: Import): Word =>
  ({
    previewed: say("Not brought in yet", "warning"),
    running: say("Being brought in", "accent"),
    done: say("Brought in", "good"),
    failed: say("Stopped", "critical"),
  })[i.status] ?? say(sentence(i.status));
export const KINDS: [string, string][] = [
  ["contacts", "People you know"],
  ["invoices", "Old invoices"],
  ["bills", "Old bills"],
];
export const kindWord = (k: string): string => Object.fromEntries(KINDS)[k] ?? sentence(k);
