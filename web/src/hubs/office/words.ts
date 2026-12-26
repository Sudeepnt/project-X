/** Plain words for what the server sends. A word it doesn't know yet still reads as words. */
import { sentence } from "@/lib/format";
import type { Access, Asked, Purchase, Trip } from "./types";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";
export interface Word {
  label: string;
  tone: Tone;
}
const say = (label: string, tone: Tone = "neutral"): Word => ({ label, tone });
const text = (map: Record<string, string>, key: string): string => map[key] ?? sentence(key);

export const ASSET_KINDS: [string, string][] = [
  ["device", "Equipment"],
  ["software", "Software"],
  ["domain", "Web address"],
  ["certificate", "Certificate"],
  ["other", "Something else"],
];
export const assetKind = (k: string): string => text(Object.fromEntries(ASSET_KINDS), k);

export const BILLING: [string, string][] = [
  ["monthly", "Every month"],
  ["yearly", "Every year"],
  ["once", "Paid once"],
];
export const perWord = (b: string | null): string =>
  text({ monthly: "a month", yearly: "a year", once: "once" }, b ?? "");

export const BUY_KINDS: [string, string][] = [
  ["device", "Equipment"],
  ["software", "Software"],
  ["service", "A service"],
  ["other", "Something else"],
];
export const buyKind = (k: string): string => text(Object.fromEntries(BUY_KINDS), k);

export const FOLDERS: [string, string][] = [
  ["finance", "Money"],
  ["tax", "Tax"],
  ["contracts", "Contracts"],
  ["people", "People"],
  ["company", "Company papers"],
  ["other", "Everything else"],
];
export const folderWord = (f: string): string => text(Object.fromEntries(FOLDERS), f);

/** A yes that was given is carried out a moment later; a no ends it. Null while it still waits, or without a card. */
export const waits = (r: Asked): boolean => r.decision_status === "pending";
export const said = (r: Asked): "yes" | "no" | "failed" | null => {
  const s = r.decision_status;
  if (s === "rejected" || s === "cancelled" || s === "expired") return "no";
  if (s === "failed") return "failed";
  if (s === "approved" || s === "executing" || s === "executed" || s === "done") return "yes";
  return null;
};

export function purchaseWord(p: Purchase): Word {
  if (p.status === "quoting")
    return p.quotes.length ? say("Needs another price", "warning") : say("Needs a price", "warning");
  if (p.status === "approved") return say("Approved", "good");
  if (p.status === "asked") {
    if (waits(p)) return say("Waiting for your yes", "warning");
    const a = said(p);
    if (a === "no") return p.decision_status === "expired" ? say("Nobody answered in time") : say("Turned down");
    if (a === "failed") return say("It couldn't be booked", "critical");
    if (a === "yes") return say("Being booked", "accent");
    return say("Asked for");
  }
  return say(sentence(p.status));
}

export function tripWord(t: Trip): Word {
  if (t.status === "approved") return say("Approved", "good");
  if (t.status === "closed") return say("Finished");
  if (t.status === "asked") {
    if (waits(t)) return say("Waiting for your yes", "warning");
    const a = said(t);
    if (a === "no") return t.decision_status === "expired" ? say("Nobody answered in time") : say("Turned down");
    if (a === "failed") return say("It couldn't be approved", "critical");
    if (a === "yes") return say("Being approved", "accent");
    return say("Asked for");
  }
  return say(sentence(t.status));
}

export function accessWord(a: Access): Word {
  if (a.left_but_still_has_it) return say("Left, still has it", "critical");
  const ticked = said(a) === "yes";
  if (a.status === "to_grant" && a.employee_status === "left") return say("Left before it was set up");
  if (a.status === "to_grant") return ticked ? say("Being marked as set up", "accent") : say("To set up", "warning");
  if (a.status === "granted") return say("Has it", "good");
  if (a.status === "to_revoke")
    return ticked ? say("Being marked as removed", "accent") : say("To take away", "warning");
  if (a.status === "revoked") return say("Taken away");
  return say(sentence(a.status));
}

export const backupWord = (s: string): Word =>
  ({
    made: say("Being checked", "accent"),
    verified: say("Checked", "good"),
    failed: say("Failed its check", "critical"),
    deleted: say("Replaced by newer ones"),
  })[s] ?? say(sentence(s));

const UNITS = ["bytes", "KB", "MB", "GB", "TB"];
export function fileSize(bytes: number): string {
  let n = bytes;
  let u = 0;
  while (n >= 1024 && u < UNITS.length - 1) {
    n /= 1024;
    u += 1;
  }
  return `${new Intl.NumberFormat(undefined, { maximumFractionDigits: n < 10 && u > 0 ? 1 : 0 }).format(n)} ${UNITS[u]}`;
}

const pad = (n: number) => String(n).padStart(2, "0");
/** Today where this person is, as the server writes days. */
export const today = (plusDays = 0): string => {
  const d = new Date();
  d.setDate(d.getDate() + plusDays);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};
