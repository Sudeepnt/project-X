/** The reads several tabs share, and the one place this hub says what to read again after a change. */
import { useEffect, useRef } from "react";
import { bpath, gpath, useApi } from "@/lib/queries";
import type { Board, Overview, SalesSettings } from "./types";

export const spath = (bid: string, path: string) => gpath(bid, `/sales${path}`);

export const useOverview = (bid: string) => useApi<Overview>(spath(bid, "/overview"));
export const useSettings = (bid: string) => useApi<SalesSettings>(spath(bid, "/settings"));
export const useBoards = (bid: string) => useApi<{ items: Board[] }>(gpath(bid, "/pipelines"));

/** Path prefixes to read again after a change anywhere in this hub (the cockpit and other areas show deals too). */
export const touched = (bid: string) => [
  gpath(bid, "/sales"),
  gpath(bid, "/deals"),
  gpath(bid, "/contacts"),
  gpath(bid, "/pipelines"),
  bpath(bid, "/strategy/pricing"),
  bpath(bid, "/finance/quotes"),
  bpath(bid, "/calendar"),
  bpath(bid, "/reminders"),
  bpath(bid, "/decisions"),
  bpath(bid, "/cockpit"),
];

/** Prices of a test are kept in a smaller box on the server than other money. */
export const LARGEST_TEST_PRICE = 2_147_483_647;

/** Work that follows a change is done in the background: read again a little later so the screen catches up. */
export function useLater(fn: () => unknown) {
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  return () => {
    for (const ms of [1500, 4000, 9000]) timers.current.push(setTimeout(() => latest.current(), ms));
  };
}
