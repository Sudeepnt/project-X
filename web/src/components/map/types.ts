/** What the map editor works on: one document, the same for the business and for our people. */
import type { Detail } from "../own/types";

export interface SetTo {
  detail: string;
  how: "value" | "ask" | "today" | "now" | "me" | "empty";
  value: unknown;
}
export interface MapAction {
  id: string;
  key: string;
  title: string;
  hidden?: boolean;
  what: string;
  who: "anyone" | "admin" | "owner";
  yes: boolean;
  when: string[];
  sets: SetTo[];
  adds: { link: string; sets: SetTo[] } | null;
}
export interface MapKind {
  id: string;
  key: string;
  title: string;
  hidden?: boolean;
  many: string;
  what: string;
  department: string;
  name_label: string;
  person: boolean;
  private: boolean;
  details: Detail[];
  actions: MapAction[];
}
export interface MapLink {
  id: string;
  key: string;
  title: string;
  hidden?: boolean;
  back: string;
  back_key: string;
  of: string;
  to: string;
  many: boolean;
  required: boolean;
  private: boolean;
}
export interface Shape {
  kinds: MapKind[];
  links: MapLink[];
  extras: { kind: string; details: Detail[] }[];
  shown: string[];
}

export interface BuiltIn {
  kind: string;
  title: string;
  many: string;
  what: string;
  department: string;
  /** Whether it is on the picture: where it starts, what was brought in, and what an own part touches. */
  drawn: boolean;
  links_to: string[];
  /** What it says already, by the names the server keeps. */
  details: string[];
}
export interface Editing {
  version: number;
  rev: number;
  shape: Shape;
  /** The ids of the parts in use now: their names for programs are fixed. */
  published: string[];
  records: Record<string, number>;
  built_in: BuiltIn[];
  draft: {
    side: "client" | "projectx";
    by: string;
    at: string | null;
    asked: { id: string; state: "waiting" | "no" | "failed"; note: string | null } | null;
  } | null;
  departments: { key: string; title: string }[];
  /** What a program calls each own kind. */
  names: Record<string, string>;
}
export interface MapChanges {
  changes: { text: string; stop: boolean; needs_owner: boolean }[];
  can_publish: boolean;
  asks_owner: boolean;
}
export interface MapVersion {
  number: number;
  at: string;
  side: "client" | "projectx";
  by: string;
  note: string;
  changes: string[];
  back_to: number | null;
}
export interface Piece {
  key: string;
  title: string;
  what: string;
  kinds: string[];
  there: boolean;
}
export type Side = "client" | "projectx";
