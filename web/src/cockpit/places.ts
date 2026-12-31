/**
 * Finding a place by its plain name, and sending an old or server-side address to the screen that has it.
 * Everything here reads the one list of areas (`AREAS`): a new hub folder is found without touching this file.
 */
import { LEGACY } from "@/hubs/legacy";
import { AREAS, areaPath, hubFor } from "@/hubs/registry";
import type { AreaTab, HubMeta } from "@/hubs/types";

export interface Place {
  key: string;
  area: HubMeta;
  tab?: AreaTab;
  /** "Money" or "Money · Invoices". */
  label: string;
  path: (bid: string) => string;
}

const norm = (s: string) =>
  s
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
/** "invoices" and "invoice" are the same word to a person looking for it. */
const stem = (w: string) => (w.length > 3 && w.endsWith("s") ? w.slice(0, -1) : w);
const words = (s: string) => norm(s).split(" ").filter(Boolean).map(stem);

export function placesOf(areas: HubMeta[] = AREAS): Place[] {
  return areas.flatMap((area) => [
    { key: area.id, area, label: area.title, path: (bid: string) => areaPath(bid, area.id) },
    // A tab with the area's own name is the area: it is listed once.
    ...area.tabs
      .filter((tab) => tab.label !== area.title)
      .map((tab) => ({
        key: `${area.id}:${tab.param ?? "tab"}:${tab.id}`,
        area,
        tab,
        label: `${area.title} · ${tab.label}`,
        path: (bid: string) => areaPath(bid, area.id, tab),
      })),
  ]);
}

/**
 * How well something typed matches a name and its other words, for a search list: 0 is "leave it out".
 * Every word typed must start a word of the name or of the other words; the name counts for more.
 */
export function matchScore(name: string, typed: string, others: string[] = []): number {
  const want = words(typed);
  if (!want.length) return 1;
  const own = words(name);
  const other = others.flatMap(words);
  let score = 0;
  for (const w of want) {
    if (own.includes(w)) score += 1;
    else if (own.some((x) => x.startsWith(w))) score += 0.8;
    else if (other.includes(w)) score += 0.5;
    else if (w.length > 1 && other.some((x) => x.startsWith(w))) score += 0.3;
    else return 0;
  }
  // Of two names that match as well, the shorter is the one meant ("Analytics" before "Analytics · Overview").
  return Math.max(0.01, score / want.length - own.length * 0.01);
}

/**
 * What a person typed into a search box, matched against every area and tab. Every word typed must be
 * found somewhere in the place (its name, its area, its other words); names that match come first.
 */
export function findPlaces(query: string, areas: HubMeta[] = AREAS, limit = 12): Place[] {
  if (!words(query).length) return [];
  return placesOf(areas)
    .map((p) => ({
      p,
      score: p.tab
        ? matchScore(p.tab.label, query, [p.area.title, p.tab.id, ...(p.tab.keywords ?? [])])
        : // An area before its own tabs when both match equally well.
          matchScore(p.area.title, query, [...(p.area.keywords ?? []), p.area.blurb]) * 1.05,
    }))
    .filter((x) => x.score > 0)
    .sort((x, y) => y.score - x.score)
    .slice(0, limit)
    .map((x) => x.p);
}

const SMALL = new Set(
  "a an the my our your to of in on for and or is are do does did we i me us it this that with what how who when where can could should will would have has any all some new get got show open go see find need want make give please much many about if more".split(
    " ",
  ),
);

/**
 * The places a whole sentence talks about ("who hasn't paid their invoices" names Invoices). Used to put
 * "Open …" links under an answer. A place counts when its name, or one of its other words, is in the sentence.
 */
export function placesIn(sentence: string, areas: HubMeta[] = AREAS, limit = 3): Place[] {
  const said = words(sentence).filter((w) => !SMALL.has(w));
  if (!said.length) return [];
  const has = (phrase: string) => {
    const ws = words(phrase).filter((w) => !SMALL.has(w));
    return ws.length > 0 && ws.every((w) => said.includes(w));
  };
  const scored: { p: Place; score: number }[] = [];
  for (const p of placesOf(areas)) {
    const own = p.tab ? p.tab.label : p.area.title;
    const others = p.tab ? (p.tab.keywords ?? []) : (p.area.keywords ?? []);
    const score = has(own) ? 3 : others.some(has) ? 1 : 0;
    if (score) scored.push({ p, score: score + (p.tab ? 0.5 : 0) });
  }
  return scored
    .sort((a, b) => b.score - a.score)
    .slice(0, limit)
    .map((s) => s.p);
}

/* ------------------------------------------------------------------ who sees what */

const RANK: Record<string, number> = { viewer: 0, editor: 1, admin: 2, owner: 3 };

/** Every member may open these, also one let into a single department: the server says the same. */
const FOR_EVERYONE = new Set(["decisions", "ask-us", "live", "own"]);

/**
 * The areas this person may see in this business. The server decides what they may open; this only keeps
 * the menu honest. `areas` on a membership (some departments only; empty or missing means all) is read when
 * the server sends it.
 */
export function visibleAreas(
  business: { role?: string; areas?: string[] | null } | undefined,
  areas: HubMeta[] = AREAS,
): HubMeta[] {
  if (!business) return areas;
  const rank = business.role ? (RANK[business.role] ?? 0) : 3;
  const only = business.areas?.length ? new Set(business.areas) : null;
  const enough = (least: string | undefined) => !least || rank >= (RANK[least] ?? 0);
  return areas
    .filter((a) => {
      if (!enough(a.minRole)) return false;
      // Closed by default, as on the server: an area that names no department belongs to the whole business.
      if (only && !FOR_EVERYONE.has(a.id) && !only.has(a.area ?? "")) return false;
      return true;
    })
    .map((a) => {
      const tabs = a.tabs.filter((t) => enough(t.minRole) && !(only && t.area && !only.has(t.area)));
      return tabs.length === a.tabs.length ? a : { ...a, tabs };
    });
}

/* ------------------------------------------------------------------ departments */

/** Where a department lives when no hub has claimed it yet (the older pages). */
const DEPARTMENT_HOME: Record<string, string[]> = {
  gtm: ["marketing", "sales", "goals"],
  finance: ["money", "books"],
  ops: ["work", "support"],
  people: ["people"],
  legal: ["legal"],
  compliance: ["legal", "office", "books"],
  admin: ["office"],
  product: ["product", "website"],
  strategy: ["strategy", "what-if"],
  network: ["village"],
  calendar: ["calendar"],
};

/**
 * The areas that belong to a department, as the server names it ("finance", "ops"). A hub says so with
 * `area` in its `meta.ts`; that is all a hub does to appear on the cockpit beside its department.
 */
export function areasOfDepartment(module: string, areas: HubMeta[] = AREAS): HubMeta[] {
  const home = (DEPARTMENT_HOME[module] ?? []).map((id) => areas.find((a) => a.id === id));
  const named = home.filter((a): a is HubMeta => !!a);
  const hubs = [...areas.filter((a) => a.area === module), ...named].filter((a) => !LEGACY.includes(a));
  if (hubs.length) return [...new Set(hubs)].slice(0, 3);
  return named.slice(0, 1);
}

/**
 * The address of the screen that explains something a department owns: among the department's areas, the
 * one with a tab by one of these names (opened on that tab), else the first; else the fallback area.
 */
export function departmentPlace(
  bid: string,
  module: string,
  tabWords: string[],
  fallback: string,
  areas: HubMeta[] = AREAS,
): string {
  const homes = areasOfDepartment(module, areas);
  const withTab = homes.find((a) => tabNamed(a, ...tabWords));
  const home = withTab ?? homes[0];
  if (!home) return areaPath(bid, fallback);
  return areaPath(bid, home.id, withTab ? tabNamed(withTab, ...tabWords) : null);
}

/* ------------------------------------------------------------------ old and server-side addresses */

/** The tab of an area that a word names (its id, its label, or one of its other words). The first word that names one wins. */
export function tabNamed(area: HubMeta, ...asked: string[]): AreaTab | undefined {
  for (const one of asked) {
    const want = words(one);
    if (!want.length) continue;
    const hit =
      area.tabs.find((t) => norm(t.id) === norm(one) || want.every((w) => words(t.label).includes(w))) ??
      area.tabs.find((t) => (t.keywords ?? []).some((k) => want.every((w) => words(k).includes(w))));
    if (hit) return hit;
  }
  return undefined;
}

/** A part of an address that is a tab's name where a record's id would be ("/people/hiring"). */
export function tabInAddress(area: HubMeta, part: string): AreaTab | undefined {
  return UUID.test(part) ? undefined : tabNamed(area, decodeURIComponent(part));
}

interface Moved {
  /** The start of an address the server writes into notifications and emails, without the first slash. */
  from: string;
  /** Areas to try, best first; the first one that exists wins. */
  to: string[];
  /** The department to fall back on (any hub that claimed it). */
  department?: string;
  /** Words that name the tab to open there. */
  tab?: string[];
  /** The kind of record the last part of the address names, when it is an id. */
  kind?: string;
}

/**
 * Addresses the server uses that are not screens by that name. One table: when a hub arrives the link goes
 * to it, and until then to the older page that shows the same thing.
 */
const MOVED: Moved[] = [
  { from: "gtm/contacts", to: ["sales", "audience"], tab: ["people", "contacts"], kind: "contact" },
  { from: "gtm/pipeline", to: ["sales", "audience"], tab: ["deals", "pipeline"] },
  { from: "gtm/deals", to: ["sales", "audience"], tab: ["deals"], kind: "deal" },
  { from: "gtm/meetings", to: ["sales", "calendar", "audience"], tab: ["meetings"], kind: "meeting_prep" },
  { from: "gtm/reviews", to: ["reputation", "inbox"], tab: ["reviews"] },
  { from: "gtm/crisis", to: ["reputation", "channels"], tab: ["crisis", "reviews", "queue"] },
  { from: "gtm/speaking", to: ["reputation", "content"], tab: ["press", "speaking"] },
  { from: "gtm", to: ["goals", "reputation"], department: "gtm" },
  { from: "finance/forecast", to: ["money", "books"], department: "finance", tab: ["forecast", "overview", "reports"] },
  { from: "finance", to: ["money", "books"], department: "finance" },
  { from: "operations/tickets", to: ["support", "work"], department: "ops", tab: ["tickets"], kind: "ticket" },
  { from: "operations", to: ["work"], department: "ops" },
  { from: "ops/vendors", to: ["work", "office"], department: "ops", tab: ["suppliers", "vendors", "buying"] },
  { from: "ops", to: ["work"], department: "ops" },
  { from: "people", to: ["people"], department: "people" },
  { from: "legal", to: ["legal"], department: "legal" },
  { from: "compliance", to: ["legal", "office", "books"], department: "compliance" },
  { from: "admin", to: ["office"], department: "admin" },
  { from: "product", to: ["product", "website"], department: "product" },
  { from: "strategy", to: ["strategy", "what-if"], department: "strategy" },
  { from: "brain/reviews", to: ["strategy", "ai-team"], tab: ["weeks"] },
  { from: "brain", to: ["strategy", "ai-team"], tab: ["score", "scorecard"] },
  { from: "incidents", to: ["product", "ai-team", "decisions"], tab: ["mistakes", "incidents"], kind: "incident" },
  { from: "activation", to: ["ai-team", "decisions"], tab: ["agreement", "practice", "shadow"] },
  { from: "reminders", to: ["calendar", "today"], tab: ["reminders"], kind: "reminder" },
  { from: "calendar", to: ["calendar", "today"] },
  { from: "network/a2a", to: ["experts"], tab: ["messages"], kind: "a2a_task" },
  { from: "network", to: ["village"], department: "network" },
  { from: "desk", to: ["experts", "help"], kind: "expert_request" },
  {
    from: "onboarding/import",
    to: ["extras", "business", "settings"],
    tab: ["moving", "import", "history", "records"],
  },
  { from: "settings/mail", to: ["ask", "office", "tools"], tab: ["mail", "mailbox"] },
  { from: "settings/calendar", to: ["calendar", "tools"], tab: ["set-up", "setup", "connect", "settings"] },
  { from: "settings/integrations", to: ["extras", "tools"], tab: ["connections"] },
  { from: "settings", to: ["settings"] },
];
/** Screens of the shell itself, which are not areas. */
const SHELL = ["today", "everything"];

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The first parts of an address that the app can make sense of, for links that come without a business. */
export function knownFirstParts(areas: HubMeta[] = AREAS): string[] {
  return [...new Set([...SHELL, ...areas.map((a) => a.id), ...MOVED.map((m) => m.from.split("/")[0] as string)])];
}

/**
 * An address inside a business that has no screen of its own ("/finance/forecast", "/incidents/<id>") to
 * the screen that shows it ("/money?tab=forecast"). Null when nothing fits. The answer always starts with
 * an area that exists, so following it can never loop.
 */
export function resolveLink(
  path: string,
  search: Record<string, unknown> = {},
  areas: HubMeta[] = AREAS,
): string | null {
  const parts = path.split("/").filter(Boolean);
  if (!parts.length) return null;
  const joined = parts.join("/");
  const rule = MOVED.filter((m) => joined === m.from || joined.startsWith(`${m.from}/`)).sort(
    (a, b) => b.from.length - a.from.length,
  )[0];
  if (!rule) return null;
  const rest = parts.slice(rule.from.split("/").length);
  const last = parts[parts.length - 1] as string;
  const keep = new URLSearchParams(
    Object.entries(search).filter(([, v]) => typeof v === "string" || typeof v === "number") as [string, string][],
  );
  const done = (to: string) => {
    const [p, q] = to.split("?");
    const merged = new URLSearchParams(q ?? "");
    for (const [k, v] of keep) if (!merged.has(k)) merged.set(k, v);
    const s = merged.toString();
    return s ? `${p}?${s}` : (p as string);
  };
  // A record: the hub that says it opens that kind shows it.
  if (rule.kind && UUID.test(last)) {
    const hub = hubFor(rule.kind);
    if (hub && areas.includes(hub)) return done(`/${hub.id}/${last}`);
  }
  const named = [...rest.filter((r) => !UUID.test(r)), ...(rule.tab ?? [])];
  const candidates = [
    ...rule.to.map((id) => (SHELL.includes(id) ? id : areas.find((a) => a.id === id))),
    ...(rule.department ? areas.filter((a) => a.area === rule.department && !LEGACY.includes(a)) : []),
  ].filter((c): c is string | HubMeta => !!c);
  // The first place that exists, unless a later one has the very tab the address names.
  const target = candidates.find((c) => typeof c !== "string" && tabNamed(c, ...named)) ?? candidates[0];
  if (!target) return null;
  if (typeof target === "string") return done(`/${target}`);
  // Never send an address back to itself.
  if (parts[0] === target.id && parts.length === 1) return null;
  const tab = tabNamed(target, ...named);
  return done(tab ? `/${target.id}?${tab.param ?? "tab"}=${encodeURIComponent(tab.id)}` : `/${target.id}`);
}
