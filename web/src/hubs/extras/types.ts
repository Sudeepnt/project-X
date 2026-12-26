/** What this hub reads from the server. Unknown extra fields and new words are fine. */

export interface ToolField {
  name: string;
  label: string;
  secret: boolean;
  required: boolean;
  hint: string;
}
export interface Tool {
  tool: string;
  title: string;
  category: string;
  description: string;
  fields: ToolField[];
  platform_available: boolean;
  platform_note: string;
  mode: "own" | "platform" | "off" | string;
  status: string;
  settings: Record<string, unknown>;
  last_error: string | null;
  webhook_url?: string;
}

export interface Step {
  do: string;
  url?: string;
  selector?: string;
  value?: string;
  secret?: string;
  text?: string;
  as?: string;
}
export interface Job {
  id: string;
  name: string;
  description: string;
  allowed_hosts: string[];
  steps: Step[];
  read_only: boolean;
  uses_secret: boolean;
}
export interface Run {
  id: string;
  script_id: string;
  script_name: string | null;
  decision_id: string | null;
  decision_status: string | null;
  decision_kind: string | null;
  status: string;
  outputs: Record<string, string>;
  screenshots: Record<string, string>;
  log: { step: number; do: string; ok: boolean; ms: number }[];
  error: string | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface Skill {
  id: string;
  title: string;
  description: string;
  module: string;
  country: string | null;
  price_minor: number;
  currency: string;
  installs: number;
  rating: number | null;
  partner: string | null;
}
export interface SkillDetail extends Skill {
  playbook: string[];
  graded_by: string;
  may_see: { key: string; what: string; details: string[] }[];
  may_do: {
    key: string;
    title: string;
    description: string;
    most: string;
    moves_money: boolean;
    can_be_undone: boolean;
  }[];
  compliance_rules: string[];
}
export interface Install {
  id: string;
  listing_id: string;
  title: string | null;
  available: boolean;
  installed_at: string | null;
  version: string;
  status: string;
  price_minor: number;
  proposed: number;
  rating: number | null;
}
export interface Signal {
  id: string;
  kind: string;
  ref: string | null;
  status: string;
  at: string;
}

export interface OpenNumbers {
  enabled: boolean;
  slug: string;
  url: string;
  preview: {
    revenue_minor: number;
    profit_minor: number;
    currency: string;
    subscriber_churn_rate: number | null;
    founder_minutes_per_day: number | null;
    compute_usd_per_day: number | null;
    approved_without_edits: number | null;
  };
}
export interface ChosenNumbers {
  enabled: boolean;
  metrics: string[];
  choices: { key: string; label: string; value: string }[];
  url: string;
}

export interface Import {
  id: string;
  kind: string;
  status: string;
  options: { chase_open?: boolean };
  rows: number;
  valid_rows: number;
  done_rows: number;
  created: number;
  already_there: number;
  problems: { row: number; reason: string }[];
  problem_count: number;
  summary: {
    columns_used?: Record<string, string>;
    from?: string | null;
    to?: string | null;
    paid_minor?: number;
    open_minor?: number;
    open_rows?: number;
    currencies?: string[];
    without_email?: number;
  };
  finished_at: string | null;
}

export interface WayOption {
  way: string;
  title: string;
  what_you_get: string;
  cost: string;
  time: string;
  free: boolean;
  suggested: boolean;
}
export interface Way {
  key: string;
  title: string;
  department: string;
  suggested: string | null;
  notes: string;
  options: WayOption[];
}
export interface Ways {
  money_style: string;
  items: Way[];
}

export interface Business {
  id: string;
  name: string;
  country: string;
  timezone: string;
  currency: string;
  practice_mode: boolean;
}
export interface Gate {
  practice_level: number;
  passed: boolean;
  checks: Record<string, boolean>;
  actions: number;
  executed: number;
  dead_jobs: Record<string, number>;
}
