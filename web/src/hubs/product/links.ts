/** Where things outside this hub live. Asked from the registry, so nothing here knows another area's layout. */
import { AREAS, areaPath, recordPath } from "@/hubs/registry";

export const decisionsPath = (bid: string) => areaPath(bid, "decisions");
export const decisionPath = (bid: string, id: string) => recordPath(bid, "decision", id) ?? `/b/${bid}/decisions/${id}`;
export const questionPath = (bid: string, id: string) => recordPath(bid, "ticket", id);
export const contactPath = (bid: string, id: string) => recordPath(bid, "contact", id);
export const websitePath = (bid: string) => areaPath(bid, "website");
export const contentPath = (bid: string) => areaPath(bid, "content", "library");
export const freedomPath = (bid: string) => areaPath(bid, "settings", "autonomy");

/** The departments the app has screens for, as the server names them. */
export const departments = (): string[] => [
  ...new Set(AREAS.map((a) => a.area).filter((a): a is string => a !== undefined)),
];

/** This hub's own addresses. */
export const productPath = (bid: string, tab?: string) => areaPath(bid, "product", tab);
export const productRecord = (bid: string, id: string) => `/b/${bid}/product/${id}`;
/** Opens the "tell customers" form with one item already ticked. */
export const announcePath = (bid: string, itemId: string) => `${productPath(bid, "releases")}&announce=${itemId}`;
