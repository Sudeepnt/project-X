/** A business's own part of the map, as this person sees it, and the things on it (`spine/map` on the server). */

export type DetailType =
  | "text"
  | "long_text"
  | "number"
  | "money"
  | "date"
  | "datetime"
  | "yes_no"
  | "choice"
  | "email"
  | "phone"
  | "link"
  | "member";

export interface Choice {
  key: string;
  title: string;
  hidden?: boolean;
}
export interface Detail {
  id: string;
  key: string;
  title: string;
  hidden?: boolean;
  hint: string;
  type: DetailType;
  choices: Choice[];
  required: boolean;
  unique: boolean;
  private: boolean;
  personal: boolean;
  stands: boolean;
}
export interface Money {
  minor: number;
  currency: string;
}
export type Value = string | number | boolean | Money | null;
export type Values = Record<string, Value>;

export interface OwnLink {
  link: string;
  title: string;
  to: string;
  many: boolean;
  required: boolean;
}
export interface OwnKind {
  key: string;
  title: string;
  many: string;
  what: string;
  department: string;
  name_label: string;
  person: boolean;
  private: boolean;
  details: Detail[];
  count: number;
  /** The detail that says where it stands, when there is one: it makes the board. */
  stands: string | null;
  links: OwnLink[];
}
export interface OwnMap {
  version: number;
  kinds: OwnKind[];
  /** The built-in kinds that have own details, or own things linked to them. */
  on: string[];
  people: { id: string; name: string }[];
  may_change: boolean;
  may_edit_map: boolean;
}

export interface OwnRow {
  id: string;
  kind: string;
  name: string;
  values: Values;
  at: string;
}
export interface Pointing {
  link: string;
  title: string;
  kind: string;
  one: string;
  items: OwnRow[];
  more: boolean;
  may_add: boolean;
}
export interface Leading {
  link: string;
  title: string;
  kind: string;
  many: boolean;
  required: boolean;
  items: { id: string; name: string }[];
}
export interface OwnAction {
  key: string;
  title: string;
  what: string;
  yes: boolean;
  asks: Detail[];
  adds: { kind: string; one: string; name_label: string; asks: Detail[] } | null;
}
export interface OwnRecord extends OwnRow {
  changed_at: string | null;
  links: { out: Leading[]; in: Pointing[] };
  actions: OwnAction[];
  /** The cards about it that wait for a yes. */
  waiting: string[];
  may_change: boolean;
}
export interface OwnBoard {
  detail: string;
  columns: { key: string; title: string; count: number; items: OwnRow[] }[];
}
export interface OnThing {
  details: { kind: string; details: Detail[]; values: Values }[];
  linked: Pointing[];
  may_change: boolean;
}
