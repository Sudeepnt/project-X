/** The reads several tabs share, and the one place this hub says what to read again after a change. */
import { bpath, useApi, useList } from "@/lib/queries";
import type { Cockpit, Item, Mistake, Monitor, Problem } from "./types";

export const OPEN_STAGES = "idea,planned,building";

export const useCockpit = (bid: string) => useApi<Cockpit>(bpath(bid, "/cockpit"));
export const useItems = (bid: string, stages: string) => useList<Item>(bpath(bid, `/product/items?status=${stages}`));
export const useProblems = (bid: string) => useApi<{ items: Problem[] }>(bpath(bid, "/product/bugs?show=open"));
export const useMonitors = (bid: string) =>
  useApi<{ items: Monitor[] }>(bpath(bid, "/product/monitors"), { refetchInterval: 20_000 });
export function useMistakes(bid: string, status: string, part: string) {
  const asked = new URLSearchParams();
  if (status !== "all") asked.set("status", status);
  if (part) asked.set("module", part);
  return useList<Mistake>(bpath(bid, `/incidents?${asked}`));
}

/** Path prefixes to read again after a change. The numbers at the top come from the cockpit. */
export const refresh = (bid: string, ...paths: string[]) => [
  ...paths.map((p) => bpath(bid, p)),
  bpath(bid, "/cockpit"),
];
