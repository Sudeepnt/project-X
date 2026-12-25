/** The shapes this hub reads. Every status and kind is a plain string: the server may grow new ones. */

export interface Check {
  id: string;
  passed: boolean;
  items: { item: string; ok: boolean; note: string }[];
  checked_at?: string;
}

export interface Step {
  id: string;
  title: string;
  due_on: string | null;
  status: string;
  milestone: boolean;
  billable_minor: number;
  last_check?: Check | null;
}

export interface Job {
  id: string;
  name: string;
  status: string;
  hold_reason: string | null;
  billing: string;
  deal_id: string | null;
  contact_id: string | null;
  customer_name?: string | null;
  contract_id?: string | null;
  currency?: string;
  started_on: string;
  due_on: string | null;
  done_at?: string | null;
  kickoff_event_id: string | null;
  tasks: Step[];
  quality_gate?: boolean;
  quality_checklist?: string[];
}

export interface Margin {
  currency: string;
  revenue_minor: number;
  time_cost_minor: number;
  other_cost_minor: number;
  margin_minor: number;
  margin_bp: number | null;
  on_time: boolean | null;
  rework: number;
}

export interface Ticket {
  id: string;
  status: string;
  kind: string;
  priority: string;
  contact_id: string | null;
  customer_name?: string | null;
  subject: string;
  body: string;
  channel: string;
  sentiment: string;
  summary: string;
  sla_due_at: string | null;
  first_response_at: string | null;
  solved_at: string | null;
  reply_draft: string | null;
  decision_id: string | null;
  product_item_id: string | null;
  article_id?: string | null;
  csat: number | null;
  created_at?: string | null;
}

export interface Article {
  id: string;
  title: string;
  body: string;
  published: boolean;
  updated_at?: string | null;
}

export interface Gap {
  id: string;
  topic: string;
  tickets: number;
  status: string;
  article_id: string | null;
  decision_id?: string | null;
}

export interface Person {
  employee_id: string;
  name: string;
  available_hours: number;
  planned_hours: number;
  free_hours: number;
  overbooked: boolean;
  plans?: { project_id: string; project_name: string | null; hours: number }[];
}
export interface Capacity {
  week: string;
  people: Person[];
}

export interface Worker {
  id: string;
  name: string;
  kind: string;
}

export interface TimeEntry {
  id: string;
  project_id: string;
  project_name: string | null;
  person_name: string | null;
  day: string;
  minutes: number;
  billable: boolean;
  note: string;
}

export interface Supplier {
  id: string;
  name: string;
  email: string;
  service: string;
  currency: string;
  status: string;
}

export interface Order {
  id: string;
  number: string;
  vendor_id: string;
  vendor_name?: string | null;
  project_id?: string | null;
  project_name?: string | null;
  description?: string;
  category?: string;
  amount_minor: number;
  currency: string;
  due_on: string;
  status: string;
  decision_id: string | null;
  bill_id: string | null;
  pay_decision_id?: string | null;
  created_at?: string | null;
}

export interface DeliverySettings {
  quality_gate: boolean;
  quality_checklist: string[];
  weekly_hours: number;
  default_cost_per_hour_minor: number;
  currency?: string;
}

export interface Health {
  contact_id: string;
  customer_name?: string | null;
  score: number;
  band: string;
  reasons: string[];
  status: string;
  alert_open: boolean;
  alert_decision_id?: string | null;
  checked_at?: string | null;
}

export interface Renewal {
  id: string;
  contract_id: string;
  contract_title?: string | null;
  contact_id?: string | null;
  customer_name?: string | null;
  ends_on: string;
  value_minor: number;
  currency: string;
  status: string;
  quote_id: string | null;
  upsell: { why?: string; score?: number; meter?: string } | null;
}

export interface StartStep {
  key: string;
  title: string;
  due: string | null;
  done_at: string | null;
  by: string | null;
}
export interface StartPlan {
  id: string;
  deal_id: string;
  deal_title?: string | null;
  contact_id?: string | null;
  customer_name?: string | null;
  started_on?: string;
  status: string;
  steps: StartStep[];
}

/** The numbers the cockpit keeps for this area. */
export interface WorkNumbers {
  open_tickets?: number;
  tickets_past_sla?: number;
  active_projects?: number;
  overdue_tasks?: number;
  csat?: number | null;
}
export interface Cockpit {
  business: { currency: string; timezone?: string };
  numbers: WorkNumbers;
}

export interface Found {
  kind: string;
  id: string;
}

/** A card waiting for a yes, as far as this hub needs it. */
export interface Card {
  id: string;
  status: string;
  title?: string;
}
