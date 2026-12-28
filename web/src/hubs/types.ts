import type { LucideIcon } from "lucide-react";

/** Where a hub sits in "Everything": the handful of plain groups a founder thinks in. */
export type HubGroup = "grow" | "customers" | "money" | "work" | "team" | "company" | "ai";

/** One tab of an area. `id` goes in the address (?tab=<id>). */
export interface AreaTab {
  id: string;
  label: string;
  /** Only when the page keeps its tab under another name in the address (an older page). Left out: "tab". */
  param?: string;
  /** Other words people might type when looking for this tab. */
  keywords?: string[];
  /** The department the tab reads from, when it is not the hub's own: someone let into the hub only does not see it. */
  area?: string;
  /** The least a person must be to see this tab. Left out: whoever sees the hub. */
  minRole?: "owner" | "admin" | "editor";
}

/**
 * One area of the business, as one page with tabs. A hub is a folder here: `meta.ts` exports `hub`,
 * `index.tsx` exports `Page`. The router, the launcher and search all read this; nothing else is registered.
 */
export interface HubMeta {
  /** The URL part: /b/<business>/<id>. Lower case, no spaces. */
  id: string;
  title: string;
  /** One plain line under the title in the launcher. */
  blurb: string;
  icon: LucideIcon;
  group: HubGroup;
  /** Lower comes first inside the group. */
  order?: number;
  /** The tabs, so search can jump straight to one. */
  tabs: AreaTab[];
  /** Other words people might type when looking for this. */
  keywords?: string[];
  /**
   * The department this belongs to, as the server names it (gtm, finance, ops, people, legal, product, strategy,
   * network, admin). A team member limited to some departments sees only those hubs.
   */
  area?: string;
  /** The least a person must be to see it at all. Left out: every member. */
  minRole?: "owner" | "admin" | "editor";
  /**
   * The kinds of record this hub can open, as the server names them ("invoice", "ticket", "contract").
   * A notification or a link that names a record finds its screen through this, wherever screens move later.
   */
  opens?: string[];
  /** Kinds of record that open inside one of its tabs instead of at an address of their own: the tab, and the name
   * the record's id goes by in the address. */
  opensIn?: Record<string, { tab: string; param: string }>;
}

/**
 * A page for someone who is not signed in: a customer reading a quote, a signer, an investor. A folder under
 * `publicpages/` with `meta.ts` exporting `pub` and `index.tsx` exporting `Page`.
 */
export interface PublicMeta {
  id: string;
  /** The address, as the server writes it into emails: "/quote/$token". */
  path: string;
}

/** One page of the employee desk: `/desk/<id>`. A folder under `deskhubs/` with the same two files. */
export interface DeskMeta {
  id: string;
  title: string;
  icon: LucideIcon;
  order?: number;
  /** Only our staff see it (not every operator). */
  staffOnly?: boolean;
  /** For people from outside who work through the desk: anyone signed in may open it, and join there. */
  outside?: boolean;
  /** The kinds of record this page can open, as for a hub. */
  opens?: string[];
}
