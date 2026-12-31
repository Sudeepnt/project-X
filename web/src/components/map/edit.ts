/** The steps of changing a map, as plain functions: a document in, a new one out. The server makes it whole. */
import { manyCalled, oneCalled } from "@/hubs/business/words";
import type { Detail, DetailType } from "../own/types";
import type { BuiltIn, Editing, MapAction, MapKind, MapLink, Shape } from "./types";

/** A name for a part made here, until it is saved. Letters and digits only, as the server asks. */
export const newId = () => crypto.randomUUID().replaceAll("-", "").slice(0, 12);

export const TYPES: [DetailType, string][] = [
  ["text", "A line of text"],
  ["long_text", "Longer text"],
  ["number", "A number"],
  ["money", "An amount of money"],
  ["date", "A date"],
  ["datetime", "A date and time"],
  ["yes_no", "Yes or no"],
  ["choice", "A choice from a list"],
  ["email", "An email address"],
  ["phone", "A phone number"],
  ["link", "A web link"],
  ["member", "Someone on the team"],
];
export const typeWord = (t: DetailType) => TYPES.find(([k]) => k === t)?.[1] ?? t;

/** A new part has a key of its own at once, so another part of the same document can point at it. */
export const newDetail = (title = "", type: DetailType = "text"): Detail => {
  const id = newId();
  return {
    id,
    key: `d${id}`,
    title,
    hint: "",
    type,
    choices: [],
    required: false,
    unique: false,
    private: false,
    personal: false,
    stands: false,
  };
};
export const newKind = (title = "", department = "ops"): MapKind => {
  const id = newId();
  return {
    id,
    key: `own_${id}`,
    title,
    many: "",
    what: "",
    department,
    name_label: "Name",
    person: false,
    private: false,
    details: [],
    actions: [],
  };
};
export const newLink = (of: string, to: string): MapLink => {
  const id = newId();
  return { id, key: `l${id}`, title: "", back: "", back_key: "", of, to, many: false, required: false, private: false };
};
export const newAction = (): MapAction => {
  const id = newId();
  return { id, key: `a${id}`, title: "", what: "", who: "anyone", yes: false, when: [], sets: [], adds: null };
};

const put = <T extends { id: string }>(list: T[], item: T): T[] =>
  list.some((x) => x.id === item.id) ? list.map((x) => (x.id === item.id ? item : x)) : [...list, item];

export const isOwn = (kind: string) => kind.startsWith("own_");
export const shownKinds = (s: Shape) => s.kinds.filter((k) => !k.hidden);
export const shownLinks = (s: Shape) => {
  const there = new Set(shownKinds(s).map((k) => k.key));
  return s.links.filter((x) => !x.hidden && there.has(x.of) && (!isOwn(x.to) || there.has(x.to)));
};
export const detailsOf = (s: Shape, kind: string): Detail[] =>
  (isOwn(kind) ? s.kinds.find((k) => k.key === kind)?.details : s.extras.find((e) => e.kind === kind)?.details) ?? [];
export const shownDetails = (s: Shape, kind: string) => detailsOf(s, kind).filter((d) => !d.hidden);

export const putKind = (s: Shape, k: MapKind): Shape => ({ ...s, kinds: put(s.kinds, k) });
/** Out of the document. What was published comes back from the server as hidden, with its records kept. */
export const dropKind = (s: Shape, key: string): Shape => ({
  ...s,
  kinds: s.kinds.filter((k) => k.key !== key),
  links: s.links.filter((x) => x.of !== key && x.to !== key),
});
export function setDetails(s: Shape, kind: string, details: Detail[]): Shape {
  if (isOwn(kind)) return { ...s, kinds: s.kinds.map((k) => (k.key === kind ? { ...k, details } : k)) };
  const others = s.extras.filter((e) => e.kind !== kind);
  return { ...s, extras: details.length ? [...others, { kind, details }] : others };
}
export function putDetail(s: Shape, kind: string, d: Detail): Shape {
  let details = put(detailsOf(s, kind), d);
  // Only one can say where it stands: choosing another moves it.
  if (d.stands) details = details.map((x) => (x.id === d.id ? x : { ...x, stands: false }));
  return setDetails(s, kind, details);
}
export const dropDetail = (s: Shape, kind: string, id: string): Shape => {
  const gone = detailsOf(s, kind).find((d) => d.id === id)?.key;
  const without = setDetails(
    s,
    kind,
    detailsOf(s, kind).filter((d) => d.id !== id),
  );
  // An action that filled it in has one thing less to do; one with nothing left to do goes with it.
  const fits = (a: MapAction) => a.hidden || a.sets.length > 0 || a.adds;
  return {
    ...without,
    kinds: without.kinds.map((k) => {
      const adds = (a: MapAction) =>
        a.adds && s.links.find((x) => x.key === a.adds?.link)?.of === kind
          ? { ...a.adds, sets: a.adds.sets.filter((x) => x.detail !== gone) }
          : a.adds;
      const actions = k.actions.map((a) => ({
        ...a,
        sets: k.key === kind ? a.sets.filter((x) => x.detail !== gone) : a.sets,
        adds: adds(a),
      }));
      return { ...k, actions: actions.filter(fits) };
    }),
  };
};
/** One up or down among the ones that are shown; hidden ones keep their place. */
export function moveDetail(s: Shape, kind: string, id: string, by: -1 | 1): Shape {
  const all = detailsOf(s, kind);
  const shown = all.filter((d) => !d.hidden);
  const other = shown[shown.findIndex((d) => d.id === id) + by];
  if (!other) return s;
  const at = all.findIndex((d) => d.id === id);
  const to = all.indexOf(other);
  const next = [...all];
  [next[at], next[to]] = [next[to] as Detail, next[at] as Detail];
  return setDetails(s, kind, next);
}
export const bringBack = <T extends { id: string; hidden?: boolean }>(list: T[], id: string): T[] =>
  list.map((x) => (x.id === id ? { ...x, hidden: false } : x));

export const putLink = (s: Shape, x: MapLink): Shape => ({ ...s, links: put(s.links, x) });
export const dropLink = (s: Shape, id: string): Shape => {
  const key = s.links.find((x) => x.id === id)?.key;
  return {
    ...s,
    links: s.links.filter((x) => x.id !== id),
    kinds: s.kinds.map((k) => ({
      ...k,
      actions: k.actions
        .map((a) => (a.adds?.link === key ? { ...a, adds: null } : a))
        .filter((a) => a.hidden || a.sets.length || a.adds),
    })),
  };
};
export const putAction = (s: Shape, kind: string, a: MapAction): Shape => ({
  ...s,
  kinds: s.kinds.map((k) => (k.key === kind ? { ...k, actions: put(k.actions, a) } : k)),
});
export const dropAction = (s: Shape, kind: string, id: string): Shape => ({
  ...s,
  kinds: s.kinds.map((k) => (k.key === kind ? { ...k, actions: k.actions.filter((a) => a.id !== id) } : k)),
});

/** A link is kept from an own thing's side. Drawn from a built-in one it is turned round; between two it can't be. */
export function between(from: string, to: string): { of: string; to: string } | null {
  if (isOwn(from)) return { of: from, to };
  return isOwn(to) ? { of: to, to: from } : null;
}

/* ------------------------------------------------------------------ words */

const plural = (word: string): string =>
  /[^aeiou]y$/i.test(word) ? `${word.slice(0, -1)}ies` : /(s|ch|sh|x)$/i.test(word) ? `${word}es` : `${word}s`;
export const guessMany = (title: string) => (title.trim() ? plural(title.trim()) : "");

export interface Named {
  key: string;
  one: string;
  many: string;
  own: boolean;
}
export function nameOf(e: Pick<Editing, "shape" | "built_in">, kind: string): Named {
  const k = e.shape.kinds.find((x) => x.key === kind);
  if (k) return { key: kind, one: k.title, many: k.many || guessMany(k.title), own: true };
  const b = e.built_in.find((x) => x.kind === kind);
  return { key: kind, one: oneCalled(kind, b?.title), many: manyCalled(kind, b?.title), own: false };
}

/** The built-in things on the picture: those the server says, and those an unsaved change has just touched. */
export function drawn(e: Editing): BuiltIn[] {
  const touched = new Set([
    ...e.shape.shown,
    ...shownLinks(e.shape).map((x) => x.to),
    ...e.shape.extras.map((x) => x.kind),
  ]);
  return e.built_in.filter((b) => b.drawn || touched.has(b.kind));
}
