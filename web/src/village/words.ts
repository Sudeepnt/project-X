/** What a deal's state means, in words, and the colour of its road. */
import type { Tone } from "./scene";
import type { DealStatus } from "./types";

export const DEAL: Record<
  DealStatus,
  { label: string; tone: Tone; badge: "accent" | "good" | "warning" | "critical" | "neutral"; live: boolean }
> = {
  talking: { label: "Talking", tone: "accent", badge: "accent", live: true },
  offered: { label: "Offer on the table", tone: "warning", badge: "warning", live: true },
  agreed: { label: "Waiting for signatures", tone: "warning", badge: "warning", live: true },
  signed: { label: "Signed by both", tone: "good", badge: "good", live: false },
  paid: { label: "Paid, not rated yet", tone: "good", badge: "good", live: false },
  closed: { label: "Finished", tone: "quiet", badge: "neutral", live: false },
  cancelled: { label: "Cancelled", tone: "quiet", badge: "neutral", live: false },
  disputed: { label: "With a mediator", tone: "critical", badge: "critical", live: false },
};

/** How much a business has done here, as storeys on its house. */
export const storeys = (paid: number): number => (paid >= 7 ? 3 : paid >= 2 ? 2 : 1);

export function waited(minutes: number): string {
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return minutes % 60 ? `${hours} h ${minutes % 60} min` : `${hours} h`;
  const days = Math.floor(hours / 24);
  return days === 1 ? "1 day" : `${days} days`;
}

/** "in 40 min", for something wanted later. */
export const dueIn = (minutes: number): string => (minutes < 1 ? "now" : `in ${waited(minutes)}`);

export const listOf = (text: string): string[] =>
  text
    .split(/[,\n]/)
    .map((t) => t.trim())
    .filter(Boolean);
