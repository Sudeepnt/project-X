import { sentence } from "@/lib/format";

export const CLIENTS = "/api/v1/bench/clients";
/** The map of the round reads its own copy of who looks after whom. */
export const ROUND = "/api/v1/village/desk";

const KIND: Record<string, string> = {
  approve: "Say yes or no to something",
  choose: "Make a choice",
  do: "Do something by hand",
  second_approval: "Give a second yes",
  finalise: "Finish an agent's work",
  take_over: "Take over what failed",
  ask: "Asked for a person",
};
export const kindWord = (kind: string): string => KIND[kind] ?? sentence(kind);

const WHO: Record<string, string> = { projectx: "Us", founder: "The owner", team: "Their team" };
export const whoWord = (who: string | null): string => (who ? (WHO[who] ?? sentence(who)) : "Settled by itself");

const DUE: Record<string, string> = {
  reply: "A customer waits for an answer",
  project: "A job for a customer is due",
  milestone: "A step of a customer's job is due",
  filing: "A return or licence is due",
};
export const dueWord = (kind: string): string => DUE[kind] ?? sentence(kind);

const ENTRY: Record<string, string> = {
  topup: "Paid in",
  hold: "Set aside for work",
  release: "Given back",
  charge: "Paid for work",
  refund: "Added by us",
  adjust: "Taken off by us",
};
export const entryWord = (kind: string): string => ENTRY[kind] ?? sentence(kind);
/** Whether the entry took money out of the wallet. Setting aside and giving back leave the balance as it was. */
export const entrySign = (kind: string): "+" | "-" | "" =>
  kind === "topup" || kind === "refund" ? "+" : kind === "charge" || kind === "adjust" ? "-" : "";

/** How long something has waited, from whole minutes. */
export function waited(minutes: number): string {
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return hours === 1 ? "1 hour" : `${hours} hours`;
  const days = Math.floor(hours / 24);
  return days === 1 ? "1 day" : `${days} days`;
}

export function countryName(code: string | null): string {
  if (!code) return "Country not given";
  try {
    return new Intl.DisplayNames(undefined, { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}
