/** What the simulation sends. Every field a screen reads is listed here; anything new from the server is ignored. */

/** One thing to do about an opinion: a place to open, or a what-if to try. It never does anything by itself. */
export interface OpinionAction {
  label?: string;
  /** The area of the client app it opens (its address part), as the server names it. */
  area?: string;
  record?: { kind?: string; id?: string };
  /** A what-if in words, shown as what will be asked. */
  ask?: string;
  /** The same what-if as exact settings, sent as they are. */
  what?: Record<string, unknown>;
}

export interface Opinion {
  id: string;
  key: string;
  level?: string;
  say: string;
  reason?: string;
  trust?: string;
  trust_reason?: string;
  based_on?: string[];
  missing?: string[];
  rests_on?: string[];
  action?: OpinionAction | null;
  trigger?: string;
  status?: string;
  as_of?: string;
  confirmed_at?: string;
  replaced_at?: string | null;
  check_on?: string | null;
  outcome?: string;
  outcome_note?: string;
  checked_at?: string | null;
}

export interface Opinions {
  label?: string;
  opinions: Opinion[];
  looked_at?: string | null;
  changed_at?: string | null;
  set_off_by?: string | null;
  track?: { checked: number; held: number };
}

export interface Compared {
  text?: string;
  typical?: Record<string, { before: number; after: number }>;
  goals?: { kind: string; label: string; before: number; after: number }[];
}

export interface Answer {
  v?: number;
  headline?: string;
  summary?: string;
  lines?: string[];
  compared?: Compared | null;
  trust?: string;
  trust_reasons?: string[];
  assumed?: string[];
  unavailable?: string[];
  months?: number;
  currency?: string;
  label?: string;
}

export interface Question {
  id: string;
  text: string;
  /** queued | running | answered | needs_more | cannot | failed, or something newer. */
  status: string;
  slow?: boolean;
  understood?: string;
  reply?: string;
  missing?: string[];
  answer?: Answer | null;
  reader?: string;
  by_button?: boolean;
  asked_by?: { as?: string; name?: string | null; you?: boolean };
  asked_at?: string;
  finished_at?: string | null;
}

export interface Idea {
  key: string;
  title: string;
  example: string;
}

export interface DeskBusiness {
  business_id: string;
  name: string;
  role?: string | null;
  currency?: string;
}

/** What a campaign or a channel brings, as the engine measures it. */
export interface Source {
  key: string;
  kind: string;
  name: string;
  contacts: number;
  share: number;
  spend_per_month_minor: number;
  cost_per_lead_minor: number | null;
  data: string;
}
