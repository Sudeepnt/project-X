/** Addresses on the server, what to read again after a change, and answering a card without leaving the page. */
import { useEffect, useRef } from "react";
import { api } from "@/lib/api";
import { bpath, gpath, useAction, useApi } from "@/lib/queries";
import type { Decision, Settings } from "./types";

/** Everything this hub shows, and the places that show the same things. */
export const touched = (bid: string) => [
  ...["reviews", "reputation", "crises", "press", "speaking", "podcast", "events"].map((p) => gpath(bid, `/${p}`)),
  bpath(bid, "/decisions"),
  bpath(bid, "/cockpit"),
  bpath(bid, "/notifications"),
];

export const useSettings = (bid: string) => useApi<Settings>(gpath(bid, "/reputation/settings"));
export const useSaveSettings = (bid: string, success: string, onDone?: () => void) =>
  useAction((v: Partial<Settings>) => api.patch<Settings>(gpath(bid, "/reputation/settings"), v), {
    invalidate: touched(bid),
    success,
    onSuccess: onDone,
  });

/** A yes is carried out in the background a few seconds later: read again until the screen has caught up. */
export function useCatchUp(bid: string): () => void {
  const read = useAction(async () => undefined, { invalidate: touched(bid) });
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  return () => {
    for (const ms of [1500, 4000, 9000, 20000, 40000]) timers.current.push(setTimeout(() => read.mutate(), ms));
  };
}

/** The founder's yes to a card shown here with its full words, with their changes to those words. */
export function useYes(bid: string, success: string, onDone?: () => void) {
  const soon = useCatchUp(bid);
  return useAction(
    (v: { id: string; change?: Record<string, unknown> }) =>
      api.post<Decision>(bpath(bid, `/decisions/${v.id}/approve`), { payload_patch: v.change ?? null }),
    {
      invalidate: touched(bid),
      success,
      onSuccess: () => {
        soon();
        onDone?.();
      },
    },
  );
}

/** "coffee, offices , " as a person types it, into a clean list. */
export const listOf = (text: string): string[] => [
  ...new Set(
    text
      .split(/[,\n]/)
      .map((t) => t.trim())
      .filter(Boolean),
  ),
];
export const looksWeb = (text: string): boolean =>
  /^https?:\/\/[^\s]+\.[^\s]+$|^https?:\/\/localhost[^\s]*$/i.test(text.trim());
export const looksMail = (text: string): boolean => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(text.trim());
/** A web address typed without its start still works. */
export const webAddress = (text: string): string => {
  const t = text.trim();
  return !t || /^https?:\/\//i.test(t) ? t : `https://${t}`;
};
