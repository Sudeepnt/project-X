/** The shapes this hub reads. Fields the server may add later are simply not listed here. */

export interface Doc {
  name?: string;
  note?: string;
  url?: string;
}
export interface Answer {
  at: string;
  asked: string;
  text: string;
}
export interface WorkEntry {
  at: string;
  by: string;
  note?: string;
  edited_draft?: boolean;
  signed?: boolean;
  decision?: string;
}
export interface Quote {
  amount_minor: number;
  currency: string | null;
  note: string | null;
}
export interface ExpertRequest {
  id: string;
  /** 1 check one thing, 2 look after it every month, 3 take it over. */
  tier: number;
  tier_name: string;
  kind: string;
  title: string;
  /** Who set it off: the founder, or one of their own rules. */
  trigger: string;
  status: string;
  packet: {
    facts?: string;
    questions?: string[];
    draft?: string;
    original_draft?: string;
    documents?: Doc[];
    answers?: Answer[];
    action?: { title?: string; summary?: string; amount_minor?: number | null; currency?: string | null };
  };
  decision_id: string | null;
  created_at: string | null;
  professional: string | null;
  accepted_at: string | null;
  respond_by: string | null;
  work_log: WorkEntry[];
  final: string | null;
  signed_off_at: string | null;
  signer_name: string | null;
  signer_licence: string | null;
  returned_reason: string | null;
  rating: number | null;
  rating_comment: string | null;
  pack: string | null;
  parent_id: string | null;
  quote: Quote | null;
  proof: { executed_at?: string | null; result?: { summary?: string } } | null;
  closed_at: string | null;
}

export interface ExpertSettings {
  /** What the AI wants to do → the kind of professional who must sign it first. */
  require: Record<string, string>;
  amount_over_minor: number | null;
  confidence_below: number | null;
  suggested: Record<string, string>;
  kinds: string[];
  kind_modules: Record<string, string[]>;
  platform_fee_usd_cents: { review: number; managed: number; takeover: number };
}
export interface Charge {
  id: string;
  kind: string;
  period: string | null;
  amount_minor: number;
  currency: string;
  status: string;
  note: string;
  created_at: string;
}
/** One thing the AI may do, as the "how far the AI may go" list names it. */
export interface AiAction {
  action_type: string;
  title: string;
  description: string;
  max_level: string;
}
export interface Pack {
  key: string;
  title: string;
  module: string;
}
export interface PendingDecision {
  id: string;
  title: string;
  kind: string;
}

export interface Partner {
  id: string;
  name: string;
  kind: string;
  contact_id: string | null;
  cadence_days: number | null;
  last_contact_at: string | null;
  notes: string;
}
export interface Connection {
  id: string;
  peer_name: string;
  /** What this business lets the other one see. */
  granted: string[];
  status: string;
}
export interface Meeting {
  ref: string;
  role: string;
  title: string;
  with: string | null;
  starts_at: string;
  ends_at: string;
  status: string;
  decision_id: string | null;
}

export interface Limits {
  topics: string[];
  currency: string;
  sell_floor_minor: number | null;
  buy_ceiling_minor: number | null;
  max_days: number | null;
  never_share: string[];
  outreach_per_day: number;
}
/** What a signed permission says. The first five are a general one; the rest belong to one approved payment. */
export interface Claims {
  kind?: string;
  exp?: number;
  may_discuss?: string[];
  currency?: string | null;
  sell_floor_minor?: number | null;
  buy_ceiling_minor?: number | null;
  max_days?: number | null;
  action?: string;
  payee?: string | null;
  amount_minor?: number | null;
  approved_at?: string | null;
}
export interface Permission {
  id: string;
  kind: string;
  claims: Claims;
  token: string;
  decision_id: string | null;
  created_at: string | null;
  expires_at: string;
  revoked: boolean;
}

export interface Offer {
  title: string;
  price_minor: number;
  currency: string;
  start: string;
  end: string;
  scope: string;
}
export interface Said {
  id: string;
  /** In a conversation they started, "user" is them; in one you started, "user" is you. */
  role: string;
  text: string;
  data?: { offer?: Offer | null; ai_generated?: boolean } | null;
  at?: string;
}
export interface LastDecision {
  id: string;
  status: string;
}
export interface Incoming {
  id: string;
  remote_agent: string;
  remote_url: string | null;
  status: string;
  offer: Offer | null;
  history: Said[];
  read_after: string | null;
  created_at: string | null;
  updated_at: string | null;
  last_decision: LastDecision | null;
}
export interface Outgoing {
  id: string;
  agent_url: string;
  agent_name: string;
  status: string;
  remote_task_id: string | null;
  history: Said[];
  decision_id: string | null;
  updated_at: string | null;
  last_decision: LastDecision | null;
}
