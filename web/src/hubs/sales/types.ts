/** What this hub reads from the server. Kinds and statuses stay plain strings: the server will grow new ones. */

export interface Overview {
  currency: string;
  timezone: string;
  /** Today on the business's own calendar, "2026-12-31". */
  today: string;
  role: string;
  boards: number;
  open_deals: number;
  open_value: { currency: string; value_minor: number }[];
  stages: {
    pipeline: string;
    pipeline_id: string;
    key: string;
    stage: string;
    /** How often a deal at this step is won, 0 to 1. */
    probability: number;
    currency: string;
    count: number;
    value_minor: number;
  }[];
  closing_this_month: number;
  need_a_look: number;
  waiting_for_yes: number;
  win_rate: number | null;
  closed: number;
  window_days: number;
}

export interface Issue {
  kind: string;
  detail: string;
}

export interface Deal {
  id: string;
  pipeline_id: string;
  pipeline_name: string | null;
  contact_id: string | null;
  customer_name: string | null;
  title: string;
  stage_key: string;
  stage_label: string;
  status: string;
  value_minor: number;
  currency: string;
  deal_type: string;
  expected_close: string | null;
  won_at: string | null;
  lost_at: string | null;
  lost_reason: string | null;
  next_action: string | null;
  next_action_at: string | null;
  notes: string | null;
  stage_entered_at: string;
  created_at: string;
  issues?: Issue[];
}

export interface FoundIssue extends Issue {
  deal_id: string;
  since: string;
  deal: Deal;
}

export interface Stage {
  key: string;
  label: string;
  kind: string;
  probability?: number;
}
export interface Board {
  id: string;
  key: string;
  name: string;
  stages: Stage[];
  is_default: boolean;
}

export interface Person {
  id: string;
  name: string | null;
  company: string | null;
  job_title: string | null;
  email: string | null;
  /** What they are called where they wrote to you, by platform. */
  handles?: Record<string, string>;
  /** How to name them in a list. */
  display?: string | null;
  source: string | null;
  last_activity_at: string | null;
  created_at: string;
}

export interface Proposal {
  id: string;
  deal_id: string;
  deal_title: string | null;
  deal_status: string | null;
  customer_name: string | null;
  customer_email: string | null;
  quote_id: string;
  quote_number: string | null;
  status: string;
  total_minor: number | null;
  currency: string | null;
  valid_until: string | null;
  decline_reason: string | null;
  decision_id: string | null;
  discount_bp: number;
  sections: { title: string; text: string }[];
  created_at: string;
}

export interface MeetingNote {
  id: string;
  event_id: string | null;
  deal_id: string | null;
  contact_id: string | null;
  text: string;
  actions: { text: string }[];
  created_at: string;
}

export interface FullDeal extends Deal {
  pipeline: Board | null;
  person: Person | null;
  proposals: Proposal[];
  meeting_notes: MeetingNote[];
  made: { kind: string; id: string; name: string }[];
}

export interface FirstEmail {
  id: string;
  subject: string;
  body: string;
  status: string;
  decision_id: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface LeadRow extends Person {
  fit_score: number | null;
  first_email: Pick<FirstEmail, "status" | "decision_id" | "sent_at"> | null;
  deal: { id: string; title: string } | null;
}

export interface Research {
  company: string | null;
  website: string | null;
  facts: { fact: string; source: string }[];
  fit_score: number;
  fit_reasons: string[];
  updated_at: string;
}

export interface Meeting {
  id: string;
  title: string;
  starts_at: string;
  ends_at: string;
  location: string | null;
  contact_id: string | null;
  customer_name: string | null;
  person_name: string | null;
  notes: number;
}

export interface Lead extends Person {
  research: Research | null;
  why_no_email: string | null;
  first_emails: FirstEmail[];
  deals: Deal[];
  meetings: Meeting[];
  meeting_notes: MeetingNote[];
  partner: { id: string; name: string } | null;
}

export interface Brief {
  meeting: string;
  starts_at: string;
  contact_id: string;
  who: { name: string | null; title: string | null; company: string | null };
  fit: { score: number; reasons: string[] } | null;
  research: { fact: string; source: string }[];
  open_deals: {
    id?: string;
    title: string;
    stage: string;
    stage_label?: string;
    value_minor: number;
    currency: string;
    next: string | null;
  }[];
  unpaid_minor: number;
  open_tickets: number;
  last_notes: { at: string; text: string; actions: { text: string }[] }[];
}

export interface PriceLine {
  line: string;
  price_minor: number;
  waiting: { decision_id: string; new_minor: number } | null;
  testing: boolean;
}
export interface SalesSettings {
  currency: string;
  price_list: PriceLine[];
  max_discount_bp: number;
  stale_days: number;
  titles: string[];
  keywords: string[];
}

export interface PriceGuide {
  deals: number;
  won: number;
  median_won_minor: number | null;
  won_range_minor: [number, number] | null;
  bands: { from_minor: number; to_minor: number; deals: number; win_rate: number }[];
}
export interface Suggestion extends PriceGuide {
  move: string;
  why: string;
}

interface Side {
  proposals: number;
  won: number;
  closed: number;
  revenue: number;
}
export interface PriceTest {
  id: string;
  line: string;
  current_minor: number;
  test_minor: number;
  min_deals: number;
  status: string;
  decision_id: string | null;
  result: {
    sides?: { current?: Side; test?: Side };
    revenue_per_closed_minor?: { current?: number; test?: number };
    winner?: string;
  } | null;
}

export interface Partner {
  id: string;
  name: string;
  kind: string;
  email: string;
  code: string;
  status: string;
  commission_bp: number;
  currency: string;
  leads: number;
  won_deals: number;
  commission_minor: number;
}

export interface KeepInTouch {
  id: string;
  name: string;
  kind: string;
  contact_id: string | null;
  cadence_days: number | null;
  last_contact_at: string | null;
  notes: string;
  status: string;
}

export interface FactSheet {
  business: string;
  summary: string;
  audience: string;
  channels: { platform: string; name: string; followers: number | null }[];
  newsletter_subscribers: number;
  monthly_reach: number;
  engagement_rate: number | null;
  customers: number;
  as_of: string;
  public: boolean;
  public_url: string | null;
}

export interface Scorecard {
  window_days: number;
  closed: number;
  win_rate: number | null;
  days_lead_to_deal: number | null;
  loss_reasons: Record<string, number>;
}
