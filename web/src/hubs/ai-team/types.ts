/** The shapes this hub reads. The server may send more; anything unknown is ignored or shown in plain words. */

export interface Words {
  kinds: Record<string, string>;
  events: Record<string, string>;
  skills: Record<string, string>;
  skill_departments: Record<string, string>;
  actions: Record<string, string>;
  departments: Record<string, string>;
}

export interface WorkDone {
  done: number;
  changed: number;
  turned_down: number;
  undone: number;
  failed: number;
}
export interface Report {
  module: string;
  title: string;
  name?: string;
  executive: string;
  status: string;
  why: string[];
  owns_packs: { key: string; title: string }[];
  numbers: Record<string, unknown>;
  briefing: { kind: string; title: string; body: string; level: string; link?: string | null }[];
  decisions_waiting: { count: number; oldest_days: number };
  open_incidents: number;
  work?: WorkDone;
}
export interface RecentWork {
  decision_id: string;
  title: string;
  status: string;
  changed: boolean;
  alone: boolean;
  at: string;
}
export interface DepartmentReport extends Report {
  work_days: number;
  recent: RecentWork[];
}

export interface Skill {
  key: string;
  module: string;
  title: string;
  loop: string;
  stage: string;
  graded_by: string;
  parts: {
    playbook: string[];
    playbook_by: string;
    tools: string[];
    policy: Record<string, string>;
    verifier: { claimed: number; proven: number; unproven: number; by_proof: Record<string, number> };
    memory: { recent_cases: number };
    handshake: string | null;
    version: { number: string; changelog: [string, string][] };
  };
}

export interface Steps {
  by: string;
  version: number;
  steps: string[];
}
export interface HowDone {
  pack: string;
  title: string;
  in_force: Steps;
  your_versions: { version: number; steps: string[]; change: string; at: string }[];
}

export interface Lessons {
  id: string;
  pack: string;
  pack_title: string;
  version: number;
  status: string;
  lessons: string[];
  tested: { decisions?: number };
  decision_id: string | null;
  shipped_at: string | null;
}
export interface SkillLessons {
  pack: string;
  versions: Lessons[];
}

export interface ActionRow {
  action_type: string;
  title: string;
  description: string;
  level: string;
  clean_streak: number;
  threshold: number;
  total_runs: number;
  total_edits: number;
  total_rejections: number;
  total_reversals: number;
  promotion_pending: boolean;
  moves_money: boolean;
}

export interface Suggested {
  pack: string;
  title: string;
  mode: string;
  limit_minor: number | null;
  currency: string;
  new_customer_asks: boolean;
  why: string;
}
export interface Asks {
  first: string;
  first_assignee_id: string | null;
  then: string | null;
  then_assignee_id: string | null;
  after_hours: number;
}
export interface Terms {
  mode: string;
  limit_minor?: number | null;
  limits?: Record<string, number>;
  new_customer_asks?: boolean;
  asks?: Asks;
}
export interface AgreedSkill extends Terms {
  pack: string;
  title: string;
  department: string;
  actions: string[];
  clean_days?: number;
  earned_by_exception?: boolean;
  shadow?: { until: string | null; drafts: number; graded: number; right: number };
}
export interface Agreement {
  agreed: boolean;
  until_then?: string;
  suggestion?: Suggested[];
  version?: number;
  agreed_at?: string;
  currency?: string;
  clean_days_needed?: number;
  packs?: AgreedSkill[];
}
export interface AgreementVersion {
  version: number;
  change: string;
  agreed_by: string;
  agreed_at: string;
  terms: Record<string, Terms>;
}

export interface Draft {
  id: string;
  action_type: string;
  title: string;
  summary: string;
  why_now: string | null;
  payload: Record<string, unknown>;
  preview: Record<string, unknown> | null;
  at: string;
  graded: { right: boolean; by: string } | null;
  note: string | null;
}
export interface Correction {
  id: string;
  pack: string;
  action_type: string;
  source: string;
  decision_id: string;
  proposed: Record<string, unknown>;
  should_have_been: Record<string, unknown>;
  reason_code: string | null;
  note: string;
  at: string;
  retired: boolean;
}

export interface Loop {
  key: string;
  title: string;
  starts_when: string;
  closed_when: string;
  packs: string[];
  checks: Record<string, boolean>;
  closed: boolean;
  outcomes_30d: number;
  unproven_30d: number;
}

export interface Piece {
  trace_id: string;
  task: string | null;
  status: string | null;
  work?: string[];
  model_calls: number;
  cost_usd: number;
  started_at: string;
}
export interface Step {
  at: string;
  kind: string;
  id: string;
  name: string;
  title?: string;
  status?: string;
  rung?: string;
  actor?: string;
  cost_usd?: number;
  ms?: number;
  cached?: boolean;
  replayable?: boolean;
  error?: string | null;
  subject?: { kind: string; id: string } | null;
}
export interface Story {
  trace_id: string;
  task: string | null;
  status: string | null;
  attempts: number | null;
  error: string | null;
  cost_usd: number;
  steps: Step[];
}
export interface Again {
  original: string | null;
  replay: string;
  same: boolean;
  cost_usd: number;
}

export interface Turns {
  waiting: { decision_id: string; title: string; waits_for: string; waits_for_title: string }[];
  order: { action: string; rank: number }[];
}

export interface Way {
  way: string;
  title: string;
  what_you_get: string;
  cost: string;
  time: string;
}
export interface Job {
  key: string;
  title: string;
  department: string;
  suggested: string;
  notes: string;
  options: Way[];
}
export interface Ways {
  money_style: string;
  styles: string[];
  items: Job[];
}
export interface Member {
  user_id: string;
  name: string;
  role: string;
}
