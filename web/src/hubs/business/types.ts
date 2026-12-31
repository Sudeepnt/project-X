/** The shapes this hub reads. The server may send more; anything unknown is ignored or shown in plain words. */

export interface Kind {
  kind: string;
  title: string;
  department: string;
  what: string;
  on_cash_loop: boolean;
  count: number;
  /** One the business added to its map itself, with what several of them are called. */
  own?: boolean;
  many?: string;
}
export interface Thing {
  id: string;
  kind: string;
  name: string;
  status: string | null;
  amount_minor: number | null;
  currency: string | null;
  company: string | null;
  stage: string | null;
  at: string | null;
}

export interface Property {
  name: string;
  type: string;
  value: unknown;
  currency?: string | null;
}
export interface LinkOut {
  via: string;
  kind: string;
  id: string;
  name: string | null;
}
export interface LinkedGroup {
  kind: string;
  via: string;
  items: { id: string; name: string; status: string | null }[];
  more: boolean;
}
export interface Trace {
  events: { type: string; at: string; actor: string; data: Record<string, unknown>; chain: string | null }[];
  events_total: number;
  decisions: { id: string; action: string; status: string; title: string; at: string }[];
}
export interface ObjectView {
  kind: string;
  type: string;
  department: string;
  what: string;
  id: string;
  name: string;
  properties: Property[];
  links: { out: LinkOut[]; in: LinkedGroup[] };
  cash_loop: {
    path: string[];
    step: number;
    before: LinkOut | null;
    after: { kind: string; id: string; name: string }[];
  } | null;
  actions: { key: string; title: string; pack: string; level: { slug: string; label: string } | null }[];
  owner_and_rules: { pack: string; title: string; department: string; by: string; says: string }[];
  trace: Trace | null;
}

export interface CustomerStory {
  contact: {
    id: string;
    name: string | null;
    email: string | null;
    company: string | null;
    stage: string;
    source: string | null;
  };
  summary: {
    currency: string;
    received_minor: number;
    invoiced_minor: number;
    still_owed_minor: number;
    overdue_invoices: number;
    open_tickets: number;
    active_projects: number;
    active_contracts: number;
    active_subscriptions: number;
    next_date: { date: string; what: string } | null;
  };
  deals: { id: string; title: string; status: string; value_minor: number | null }[];
  payments: { id: string; amount_minor: number; status: string; paid_on: string | null }[];
  invoices: { id: string; number: string; status: string; total_minor: number; due: string | null }[];
  subscriptions: { id: string; status: string; renews: string | null }[];
  tickets: { id: string; subject: string; status: string; opened: string | null }[];
  projects: { id: string; name: string; status: string; due: string | null }[];
  contracts: { id: string; title: string; status: string; ends: string | null }[];
  obligations: { id: string; text: string; due: string }[];
  meetings: { id: string; title: string; starts: string | null }[];
  recent_touches: { kind: string; channel: string | null; on: string | null }[];
}

export interface DateItem {
  date: string;
  days_left: number;
  overdue: boolean;
  kind: string;
  department: string;
  title: string;
  entity: { kind: string; id: string };
  amount_minor?: number | null;
}
export interface Dates {
  overdue: number;
  total: number;
  items: DateItem[];
}

export interface Ontology {
  cash_loop: string[];
  effects: { cause: string; effect: string; driver: string; moves: string }[];
}
export interface ObjectTypes {
  types: {
    kind: string;
    title: string;
    department: string;
    what: string;
    links: { via: string; to: string }[];
    linked_from: { kind: string; via: string }[];
    packs: string[];
  }[];
}

export interface Entry {
  seq: number;
  type: string;
  occurred_at: string;
  actor_type: string;
  actor_id: string | null;
  subject_type: string | null;
  subject_id: string | null;
  data: Record<string, unknown>;
  hash: string;
}
export interface Verified {
  ok: boolean;
  checked: number;
  head_seq: number;
  first_broken_seq: number | null;
  problem: string | null;
}
