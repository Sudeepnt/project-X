/** The reads several tabs share, and the one place this hub says which lists to refresh after a change. */
import type { Loaded } from "@/components/kit";
import { bpath, useApi, useList } from "@/lib/queries";
import type { Cockpit, Job, Supplier, Worker } from "./types";

/** The business's own currency, for amounts that carry none. */
export function useCurrency(bid: string): string | undefined {
  return useApi<Cockpit>(bpath(bid, "/cockpit")).data?.business.currency;
}

export const useCockpit = (bid: string) => useApi<Cockpit>(bpath(bid, "/cockpit"));

/** Jobs that can still take time, hours or an order. */
export const useOpenJobs = (bid: string) => useList<Job>(bpath(bid, "/ops/projects?status=active,on_hold"));
export const useWorkers = (bid: string) => useList<Worker>(bpath(bid, "/ops/workers"));
export const useSuppliers = (bid: string) => useList<Supplier>(bpath(bid, "/ops/vendors"));

/** Path prefixes to read again after a change. The numbers at the top come from the cockpit. */
export const refresh = (bid: string, ...paths: string[]) => [
  ...paths.map((p) => bpath(bid, p)),
  bpath(bid, "/cockpit"),
];

type Query<T> = Parameters<typeof Loaded<T>>[0]["query"];
/** Lets the kit's "loading, then try again, then the data" wrap a list read with useList. */
export function listQuery<T>(list: { rows: T[] | undefined; error: unknown; refetch: () => unknown }): Query<T[]> {
  return { data: list.rows, error: list.error, refetch: list.refetch } as unknown as Query<T[]>;
}
