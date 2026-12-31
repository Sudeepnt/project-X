/** Reading and changing a business's own things. */
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import type { OwnMap, OwnRecord, Values } from "./types";

export const useOwnMap = (bid: string) => useApi<OwnMap>(bpath(bid, "/map"));

/** Everything a change to an own thing can show up on. */
export const touched = (bid: string) => [bpath(bid, "/map"), bpath(bid, "/twin/kinds")];

export const ownPath = (bid: string, id?: string) => `/b/${bid}/own${id ? `/${encodeURIComponent(id)}` : ""}`;

export interface Filled {
  name?: string;
  values: Values;
  links: Record<string, string | string[] | null>;
}
export const useAdd = (bid: string, kind: string, done: (r: OwnRecord) => void) =>
  useAction((body: Filled) => api.post<OwnRecord>(bpath(bid, `/map/things/${kind}`), body), {
    invalidate: touched(bid),
    quiet: true,
    onSuccess: done,
  });
export const useChange = (bid: string, id: string, done?: (r: OwnRecord) => void, success?: string) =>
  useAction((body: Partial<Filled>) => api.patch<OwnRecord>(bpath(bid, `/map/thing/${id}`), body), {
    invalidate: touched(bid),
    quiet: true,
    success,
    onSuccess: done,
  });
