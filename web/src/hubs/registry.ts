import type { DeskMeta, HubMeta, PublicMeta } from "./types";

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
  return HUBS.find((h) => h.opens?.includes(kind));
}
export const recordPath = (bid: string, kind: string, id: string): string | null => {
  const hub = hubFor(kind);
  return hub ? `/b/${bid}/${hub.id}/${id}` : null;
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
