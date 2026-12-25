import { HUBS } from "../registry";

const OWN = "money";
const SETTINGS = ["settings", "setup"];

/**
 * Where the business says how it is paid (bank details, who is invoicing). That is another area's screen,
 * so it is found by what it offers, not by a name written here.
 */
export function settingsLink(bid: string): { to: string; search?: Record<string, string> } {
  const books = HUBS.find((h) => h.area === "finance" && h.id !== OWN && h.tabs.some((t) => SETTINGS.includes(t.id)));
  const tab = books?.tabs.find((t) => SETTINGS.includes(t.id));
  return books && tab ? { to: `/b/${bid}/${books.id}`, search: { tab: tab.id } } : { to: `/b/${bid}/settings` };
}
