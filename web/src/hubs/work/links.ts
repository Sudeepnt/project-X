/** Where things outside this hub live. Asked from the registry, so nothing here knows another area's layout. */
import { areaPath, recordPath } from "@/hubs/registry";

export const decisionPath = (bid: string, id: string) => recordPath(bid, "decision", id) ?? `/b/${bid}/decisions/${id}`;
export const contactPath = (bid: string, id: string) =>
  recordPath(bid, "contact", id) ?? areaPath(bid, "audience", "people");
export const dealsPath = (bid: string) => areaPath(bid, "audience", "deals");
export const quotePath = (bid: string, id: string) => recordPath(bid, "quote", id);
export const billPath = (bid: string, id: string) => recordPath(bid, "bill", id);
export const productItemPath = (bid: string, id: string) => recordPath(bid, "product_item", id);

export const supportPath = (bid: string, tab?: string) => areaPath(bid, "support", tab);

/** This hub's own addresses. */
export const workPath = (bid: string, tab?: string) => areaPath(bid, "work", tab);
export const workRecord = (bid: string, id: string) => `/b/${bid}/work/${id}`;
