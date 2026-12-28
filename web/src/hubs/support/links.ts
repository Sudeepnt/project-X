/** Where things live. Other areas are asked from the registry, so nothing here knows another area's layout. */
import { areaPath, recordPath } from "@/hubs/registry";

export const HUB = "support";
export const tabPath = (bid: string, tab?: string) => areaPath(bid, HUB, tab);
export const ownRecord = (bid: string, id: string) => `/b/${bid}/${HUB}/${id}`;
export const decisionPath = (bid: string, id: string) => recordPath(bid, "decision", id) ?? `/b/${bid}/decisions/${id}`;
export const contactPath = (bid: string, id: string) =>
  recordPath(bid, "contact", id) ?? areaPath(bid, "audience", "people");
export const productItemPath = (bid: string, id: string) => recordPath(bid, "product_item", id);
export const mailPath = (bid: string) => areaPath(bid, "ask", "mail");
export const websitePath = (bid: string) => areaPath(bid, "website");
