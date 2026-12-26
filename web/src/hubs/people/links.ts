/** Where things outside this hub live. Asked from the registry, so nothing here knows another area's layout. */
import { areaPath, HUBS, recordPath } from "@/hubs/registry";

export const decisionPath = (bid: string, id: string) => recordPath(bid, "decision", id) ?? `/b/${bid}/decisions/${id}`;
export const decisionsPath = (bid: string) => `/b/${bid}/decisions`;
/** A bill in the books, when some area says it opens bills. */
export const billPath = (bid: string, id: string) => recordPath(bid, "bill", id);
/** The list of bills, found by what it offers rather than by a name written here. */
export function billsPath(bid: string): string | null {
  const books = HUBS.find((h) => h.opens?.includes("bill"));
  const tab = books?.tabs.find((t) => t.id === "bills");
  return books ? areaPath(bid, books.id, tab ?? null) : null;
}

/** This hub's own addresses. */
export const peoplePath = (bid: string, tab?: string) => areaPath(bid, "people", tab);
