/** What the server sends about our own company (spine/platform_numbers.py, stages.py, open_questions.py). */

export interface Numbers {
  month: string;
  businesses: { active: number; paying: number };
  revenue: {
    subscriptions_usd: number;
    fees_by_kind_minor: Record<string, Record<string, number>>;
    total_usd: number;
  };
  compute_usd_this_month: number;
  gross_margin_usd: number;
  compute_share_of_revenue: number | null;
  churn_30d: number | null;
  unit_economics: {
    plan: string;
    businesses: number;
    price_usd: number;
    compute_usd_per_business: number;
    compute_share: number | null;
    businesses_over_20pct: number;
  }[];
  as_of: string;
}

export type Checks = Record<string, boolean>;

export interface Gate {
  stage: number;
  title: string;
  passed: boolean;
  deliverables: Checks;
  proof: Checks;
  evidence: Record<string, unknown>;
}

export interface PassMark {
  passed: boolean;
  checks: Checks;
  months: { month: string; net_minor: number }[];
  founder_minutes_per_day: number;
  loops_not_closed: string[];
  rescues_90d: Record<string, number>;
}

export interface Stages {
  current_stage: number;
  gates: Gate[];
  company_zero: { id: string | null; pass_mark: PassMark | null };
  facts: Record<string, string | null>;
  as_of: string;
}

interface Asked {
  question: string;
  target: string;
  verdict: string;
  needs: string;
}
interface Cohort {
  businesses: number;
  still_paying: number;
  share: number | null;
  monthly_churn: number | null;
}
export interface OpenQuestions {
  retention: Asked & { after_6_months: Cohort; after_12_months: Cohort };
  small_models: Asked & {
    calls_90_days: number;
    answered_on_cheapest_rung: number;
    cheap_failure_rate: number | null;
    own_models_live: { task: string; pass_rate: number }[];
  };
  village: Asked & {
    deals_started: number;
    signed_by_both: number;
    paid: number;
    paid_value_minor: Record<string, number>;
    paid_share_of_started: number | null;
  };
  desk_structure: Asked & {
    default_structure: string;
    countries: {
      country: string;
      structure: string;
      verified_professionals: number;
      engagements: number;
      serving_without_confirmation: boolean;
    }[];
  };
}
