/** What the server sends to this area. Only the fields these screens read; anything newer is ignored. */

export interface Target {
  id: string;
  title: string;
  metric: string;
  label?: string;
  unit?: string;
  module?: string;
  target: number;
  direction: string;
  due_date: string;
  start_value: number | null;
  status: string;
  value?: number | null;
  progress?: number | null;
  would_be?: string;
}
export interface Targets {
  currency: string;
  items: Target[];
}
export interface Measure {
  metric: string;
  module: string;
  label: string;
  unit: string;
  direction: string;
  value: number | null;
}
export interface FoundRisk {
  key: string;
  severity: string;
  module: string;
  message: string;
}
export interface Overview {
  numbers: Record<string, Record<string, unknown> | undefined>;
  risks: FoundRisk[];
  objectives: Target[];
}

export interface AgendaItem {
  rank: number;
  key: string;
  owner: string;
  owner_role?: string;
  title: string;
  why?: string;
  moves?: string;
  needs_founder?: boolean;
  decision_ids?: string[];
  link?: string | null;
  carried_weeks?: number;
}
export interface Agenda {
  week: string;
  headline: string;
  items: AgendaItem[];
}
export interface Coach {
  lines: string[];
  meaning: string[];
}

export interface Risk {
  id: string;
  key: string;
  title: string;
  source: string;
  module: string;
  severity: string;
  likelihood: number;
  impact: number;
  score: number;
  status: string;
  mitigation: string;
  owner_user_id: string | null;
  first_seen: string;
  last_seen: string;
  review_by: string | null;
  closed_at: string | null;
  closed_reason: string;
}
export interface Risks {
  items: Risk[];
  summary: { open: number; unowned: number; top_score: number };
}
export interface Member {
  user_id: string;
  name: string;
  email: string;
}

export interface ScoreWeek {
  week_ending: string;
  score: number;
  actions: number;
}
export interface ModuleScore {
  module: string;
  score: number;
  failures: number;
  money: number;
  throughput: number;
  override_rate: number | null;
  actions: number;
  weeks?: ScoreWeek[];
  still_adapting?: boolean;
  still_recovering?: boolean;
  adaptation_days?: number | null;
  recovery_days?: number | null;
}
export interface Scorecard {
  modules: ModuleScore[];
  overall: { score: number | null; override_rate: number | null; cost_usd_this_week: number };
}
export interface Signal {
  key: string;
  label?: string;
  module: string;
  status: string;
  recent: number | null;
  usual: number | null;
  since?: string | null;
}
export interface Conditions {
  careful_in: Record<string, string>;
  signals: Signal[];
}

export interface Forecast {
  id: string;
  decision_id: string | null;
  module: string;
  metric: string;
  label?: string;
  unit?: string;
  baseline: number | null;
  expected: number | null;
  confidence: number;
  due_at: string;
  status: string;
  actual: number | null;
  note: string | null;
}
export interface TrackRecord {
  checked: number;
  hit_rate: number | null;
  buckets: { said: number; came_true: number; forecasts: number }[];
  open: number;
  unmeasurable: number;
}
export interface Forecasts {
  currency?: string;
  items: Forecast[];
  track_record: TrackRecord;
}
export interface Prediction {
  ready: boolean;
  why?: string;
  currency?: string;
  last_month_minor?: number;
  low_minor?: number;
  likely_minor?: number;
  high_minor?: number;
  based_on?: { stretches: number; businesses: number };
  skill?: { checked: number; skill: number | null } | null;
}

export interface Driver {
  key: string;
  label: string;
  unit: string;
  currency: string | null;
  status: string;
  note: string;
  quality?: { observations?: number };
  breakdown?: Record<string, number>;
  summary: { mean: number; p10: number; p50: number; p90: number } | null;
}
export interface Drivers {
  quality_score: number;
  conditions_changed: string[];
  drivers: Driver[];
}

export interface WeekReview {
  week: string;
  as_of?: string;
  three_numbers?: {
    revenue_minor: number | null;
    profit_minor: number | null;
    churn_rate: number | null;
    currency: string | null;
  };
  inputs?: {
    loops_closed_7d?: number;
    founder_override_rate_30d?: number | null;
    compute_usd_30d?: number;
    compute_within_rule?: boolean;
    compute_rule?: string;
  };
  scorecard?: Scorecard;
  incidents?: {
    count: number;
    rescues: number;
    open: number;
    items: { id: string; module: string; title: string; status: string; occurred_at: string }[];
  };
  forecast_against_actual?: TrackRecord & { items: Forecast[] };
}
export interface MondayNote {
  week: string;
  summary: string;
  risks: FoundRisk[];
  objectives: { id: string; title: string; status: string; progress: number | null }[];
}

export interface Idea {
  id: string;
  idea: string;
  promise: string;
  landing_page_id: string | null;
  target_signups: number;
  target_conversations: number;
  deadline: string;
  status: string;
  conversations: { at: string; who: string; outcome: string; note?: string }[];
  result: { decided_on?: string } | null;
  progress?: {
    signups: number;
    views: number;
    signup_rate: number | null;
    conversations: number;
    conversations_logged: number;
    days_left: number;
  };
}
export interface LandingPage {
  id: string;
  title: string;
  status: string;
  public_url?: string;
}

export interface Pack {
  id: string;
  period: string;
  status: string;
  waiting?: boolean;
  decision_id: string | null;
  sections: { title: string; text: string }[];
  created_at?: string | null;
  sent_at: string | null;
}
