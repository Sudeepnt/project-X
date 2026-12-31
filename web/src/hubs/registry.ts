import { LEGACY } from "./legacy";
import type { AreaTab, DeskMeta, HubMeta, PublicMeta } from "./types";

type Loader = () => Promise<Record<string, unknown>>;

const metas = import.meta.glob<{ hub: HubMeta }>("./*/meta.ts", { eager: true });
const pages = import.meta.glob<Record<string, unknown>>("./*/index.tsx");
const deskMetas = import.meta.glob<{ desk: DeskMeta }>("../deskhubs/*/meta.ts", { eager: true });
const deskPages = import.meta.glob<Record<string, unknown>>("../deskhubs/*/index.tsx");

const byOrder = <T extends { order?: number; title: string }>(a: T, b: T) =>
  (a.order ?? 50) - (b.order ?? 50) || a.title.localeCompare(b.title);

/** Every hub of the client side, found by folder. */
export const HUBS: HubMeta[] = Object.values(metas)
  .map((m) => m.hub)
  .sort(byOrder);
export const hubLoader = (id: string): Loader => pages[`./${id}/index.tsx`] as Loader;

const publicMetas = import.meta.glob<{ pub: PublicMeta }>("../publicpages/*/meta.ts", { eager: true });
const publicPages = import.meta.glob<Record<string, unknown>>("../publicpages/*/index.tsx");
/** Pages for people who are not signed in (a quote to accept, a contract to sign), found by folder. */
export const PUBLIC_PAGES: PublicMeta[] = Object.values(publicMetas).map((m) => m.pub);
export const publicLoader = (id: string): Loader => publicPages[`../publicpages/${id}/index.tsx`] as Loader;

/** Every extra page of the employee desk, found by folder. */
export const DESK_PAGES: DeskMeta[] = Object.values(deskMetas)
  .map((m) => m.desk)
  .sort(byOrder);
export const deskLoader = (id: string): Loader => deskPages[`../deskhubs/${id}/index.tsx`] as Loader;

/**
 * Where a record lives on screen: the hub that says it can open that kind. Links to records go through this
 * ("/b/<business>/<hub>/<id>"), so no screen has to know where another screen keeps things.
 */
export function hubFor(kind: string): HubMeta | undefined {
  // What a business added to its own map ("own_case") has one area for all of it.
  if (kind.startsWith("own_")) return HUBS.find((h) => h.id === "own");
  // Hubs first; then the older pages that open a record at their own address (a goal, a decision).
  return HUBS.find((h) => h.opens?.includes(kind)) ?? LEGACY.find((h) => h.opens?.includes(kind));
}
export const recordPath = (bid: string, kind: string, id: string): string | null => {
  const hub = hubFor(kind);
  if (hub) return `/b/${bid}/${hub.id}/${id}`;
  for (const area of [...HUBS, ...LEGACY]) {
    const inside = area.opensIn?.[kind];
    if (inside) return `/b/${bid}/${area.id}?tab=${inside.tab}&${inside.param}=${encodeURIComponent(id)}`;
  }
  return null;
};

export const GROUPS: { id: HubMeta["group"]; title: string }[] = [
  { id: "grow", title: "Grow" },
  { id: "customers", title: "Customers" },
  { id: "money", title: "Money" },
  { id: "work", title: "Work" },
  { id: "team", title: "Team" },
  { id: "company", title: "Company" },
  { id: "ai", title: "Your AI team" },
];

/**
 * Every area a person can open on the client side: the hubs, then the older pages (`legacy.ts`), in the
 * order of the groups. The launcher ("Everything"), search and pins read this one list. A hub that takes
 * the address of an older page is left out here and in the router: the page that exists keeps working.
 */
const groupIndex = (g: HubMeta["group"]) => {
  const i = GROUPS.findIndex((x) => x.id === g);
  return i < 0 ? GROUPS.length : i;
};
const legacyIds = new Set(LEGACY.map((l) => l.id));
export const AREAS: HubMeta[] = [...HUBS.filter((h) => !legacyIds.has(h.id)), ...LEGACY].sort(
  (a, b) => groupIndex(a.group) - groupIndex(b.group) || byOrder(a, b),
);
export const areaById = (id: string): HubMeta | undefined => AREAS.find((a) => a.id === id);

/** The address of an area, or of one tab in it. Every link into an area goes through this. */
export function areaPath(bid: string, id: string, tab?: string | AreaTab | null): string {
  const base = `/b/${bid}/${id}`;
  if (!tab) return base;
  const t = typeof tab === "string" ? (areaById(id)?.tabs.find((x) => x.id === tab) ?? { id: tab, label: tab }) : tab;
  return `${base}?${t.param ?? "tab"}=${encodeURIComponent(t.id)}`;
}
