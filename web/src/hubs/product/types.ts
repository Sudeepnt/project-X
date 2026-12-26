/** What the server sends for this area. Statuses and kinds are plain strings: it may grow new ones. */

export interface Item {
  id: string;
  title: string;
  kind: string;
  description: string;
  status: string;
  effort: number;
  requesters: number;
  value_minor: number;
  spec: string | null;
  spec_status: string;
  shipped_at: string | null;
  created_at?: string | null;
}

export interface FixBy {
  severity: string;
  /** A calendar day. */
  fix_by: string;
  overdue: boolean;
  /** Null until it is fixed; 0 means the same day. */
  days_to_fix: number | null;
  reported_at?: string;
}

export interface Problem extends FixBy {
  item_id: string;
  title: string;
  status: string;
}

export interface Release {
  id: string;
  version: string;
  notes: string;
  contents: { id: string; title: string; kind: string }[];
  published_at: string | null;
}
export interface Published extends Release {
  messages_to_approve: number;
}

export interface Asker {
  ticket_id: string;
  subject: string;
  summary: string;
  contact_id: string | null;
  customer_name: string | null;
  at: string;
}
export interface WholeItem extends Item {
  bug: FixBy | null;
  asked_by: Asker[];
  release: Release | null;
}

export interface Monitor {
  id: string;
  name: string;
  url: string;
  status: string;
  down_since: string | null;
  uptime_30d: number | null;
  every_minutes: number;
  expect_text: string | null;
  last_checked_at: string | null;
  last_error: string | null;
}

export interface Usage {
  daily_active: number;
  weekly_active: number;
  monthly_active: number;
  funnel: { step: string; users: number }[];
  retention: { week: string; joined: number; active_week_4: number; retention: number | null }[];
  events: { name: string; users: number; last_at: string }[];
}

export interface Mistake {
  id: string;
  kind: string;
  module: string;
  action_type: string | null;
  severity: number;
  title: string;
  source: { type: string; id: string };
  occurred_at: string;
  status: string;
  rescued: boolean;
  cause: string | null;
  fix: string | null;
  closed_at: string | null;
  post_id: string | null;
}

export interface Found {
  kind: string;
  id: string;
}
export interface Cockpit {
  business: { currency: string };
  numbers: { open_items?: number };
}
export interface BusinessRecord {
  settings?: { incidents?: { mistakes_become_posts?: boolean } };
}
