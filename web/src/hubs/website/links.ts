/** Where things outside this hub live. Asked from the registry, so nothing here knows another area's layout. */
import { areaPath, recordPath } from "@/hubs/registry";

export const decisionPath = (bid: string, id: string) => recordPath(bid, "decision", id) ?? `/b/${bid}/decisions/${id}`;
/** A person, on the page that keeps people. */
export const contactLink = (bid: string, id: string): { to: string; search?: Record<string, string> } => {
  const own = recordPath(bid, "contact", id);
  return own ? { to: own } : { to: `/b/${bid}/audience`, search: { contact: id } };
};
export const brandPath = (bid: string) => areaPath(bid, "brand");

/** This hub's own addresses. */
export const sitePath = (bid: string, siteId?: string | null) => `/b/${bid}/website${siteId ? `/${siteId}` : ""}`;
