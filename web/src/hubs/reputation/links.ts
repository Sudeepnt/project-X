/** Where things live. Other areas are asked from the registry, so nothing here knows another area's layout. */
import { areaById, areaPath, recordPath } from "@/hubs/registry";

export const HUB = "reputation";
export const tabPath = (bid: string, tab: string) => areaPath(bid, HUB, tab);
export const ownRecord = (bid: string, id: string) => `/b/${bid}/${HUB}/${id}`;
export const personPath = (bid: string, id: string) => recordPath(bid, "contact", id) ?? areaPath(bid, "audience");
export const inboxPath = (bid: string) => areaPath(bid, "inbox");
export const channelsPath = (bid: string) => areaPath(bid, "channels", "accounts");
export const brandPath = (bid: string) => areaPath(bid, "brand");
export const ideasPath = (bid: string) => areaPath(bid, "campaigns", "library");
export const runningPath = (bid: string) => areaPath(bid, "campaigns", "active");
export const goalsPath = (bid: string) => areaPath(bid, "goals");
export const adsPath = (bid: string) => areaPath(bid, "ads");
export const contentPath = (bid: string) => areaPath(bid, "content");
export const settingsPath = (bid: string) => areaPath(bid, "settings", "business");
export const websitePath = (bid: string, tab?: string) => (areaById("website") ? areaPath(bid, "website", tab) : null);
export const questionsPath = (bid: string) => (areaById("work") ? areaPath(bid, "work", "questions") : null);

/** The screen where an ability's own work is done, from the address the server gives for it. */
const PLACE: Record<string, [area: string, tab?: string]> = {
  "landing-pages": ["pages"],
  links: ["pages"],
  contacts: ["audience", "people"],
  deals: ["audience", "deals"],
  sequences: ["email"],
  newsletter: ["email"],
  discord: ["channels", "accounts"],
  payments: ["audience", "payments"],
  experiments: ["analytics", "experiments"],
  compliance: ["settings", "compliance"],
};
export function placeOf(bid: string, endpoints: string[]): { to: string; title: string } | null {
  for (const e of endpoints) {
    const part = e.split("/").filter(Boolean)[1] ?? "";
    const [id, tab] = PLACE[part] ?? [part];
    const area = areaById(id);
    if (area) return { to: areaPath(bid, id, tab), title: area.title };
  }
  return null;
}
/** Where each kind of outside thing is connected. */
export function connectPath(bid: string, kind: string): string {
  const id = { channel: "channels", ad_account: "ads" }[kind] ?? "tools";
  return areaPath(bid, areaById(id) ? id : "settings");
}
