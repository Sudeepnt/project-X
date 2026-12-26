/** Where things live. Other areas are asked from the registry, so nothing here knows another area's layout. */
import { areaPath, recordPath } from "@/hubs/registry";

export const tabPath = (bid: string, tab: string) => areaPath(bid, "sales", tab);
export const ownRecord = (bid: string, id: string) => `/b/${bid}/sales/${id}`;
export const decisionPath = (bid: string, id: string) => recordPath(bid, "decision", id) ?? `/b/${bid}/decisions/${id}`;
export const decisionsPath = (bid: string) => areaPath(bid, "decisions");
export const boardPath = (bid: string) => areaPath(bid, "audience", "deals");
export const audiencePath = (bid: string) => areaPath(bid, "audience", "people");
/** Everything the business knows about one person: their messages, payments and consent. */
export const personPath = (bid: string, id: string) => `${areaPath(bid, "audience", "people")}&contact=${id}`;
export const otherRecord = (bid: string, kind: string, id: string) => recordPath(bid, kind, id);
export const remindersPath = (bid: string) => areaPath(bid, "calendar", "reminders");
export const brandPath = (bid: string) => areaPath(bid, "brand");
