/** The shapes this hub reads. Every status and kind is a plain string: the server may grow new ones. */

export interface Employee {
  id: string;
  name: string;
  email: string;
  role: string;
  team: string;
  manager_id: string | null;
  start_date: string;
  end_date: string | null;
  status: string;
  monthly_salary_minor: number;
  currency: string;
}

/** The names-only list every member may read. */
export interface Person {
  id: string;
  name: string;
  role: string;
  team: string;
  status: string;
}

export interface Leave {
  id: string;
  employee_id: string;
  employee_name?: string | null;
  start_date: string;
  end_date: string;
  days: number;
  kind: string;
  status: string;
  decision_id?: string | null;
  asked_at?: string | null;
}
export interface Allowance {
  year: number;
  days_per_year: number;
  used: { employee_id: string; year: number; days: number }[];
}
export interface LeaveAsked {
  id: string;
  days: number;
  status: string;
  decision_id: string | null;
}

export interface PayRun {
  id: string;
  period: string;
  pay_date: string;
  employees: number;
  gross_minor: number;
  withheld_minor: number;
  net_minor: number;
  currency: string;
  status: string;
  decision_id: string | null;
}
export interface Claim {
  id: string;
  employee_id: string | null;
  employee_name?: string | null;
  paid_by: string;
  spent_on?: string | null;
  created_at?: string | null;
  amount_minor: number;
  currency: string;
  category: string;
  description: string;
  status: string;
  bill_id: string | null;
  payment_decision_id?: string | null;
}

export interface Freelancer {
  id: string;
  name: string;
  email: string;
  currency: string;
  rate_minor: number | null;
  status: string;
  created_at?: string | null;
}
export interface FreelancerInvoice {
  bill_id: string;
  contractor_id: string | null;
  contractor_name: string;
  reference: string;
  amount_minor: number;
  currency: string;
  due_date: string;
  status: string;
  decision_id: string | null;
  paid_at: string | null;
}
export interface InvoiceRecorded {
  bill_id: string;
  amount_minor: number;
  status: string;
}

export interface Rule {
  id: string;
  title: string;
  version: number;
  updated_at?: string | null;
  acknowledged_by: string[];
}
export interface RuleText {
  id: string;
  title: string;
  body: string;
  version: number;
  updated_at?: string | null;
  acknowledged?: { employee_id: string; at: string }[];
}

export interface Review {
  id: string;
  employee_id: string;
  employee_name?: string | null;
  cycle: string;
  due_date: string;
  status: string;
  rating: number | null;
  goals: string[] | null;
  self_notes: string | null;
  manager_notes: string | null;
  completed_at?: string | null;
}

export interface Course {
  id: string;
  title: string;
  url: string;
  required_for: string[];
  due_days: number;
  enrolled: number;
  done: number;
}
export interface Enrolment {
  id: string;
  employee_id: string;
  employee_name?: string | null;
  course_id?: string;
  course: string;
  url?: string;
  due_date: string;
  done: boolean;
  completed_at?: string | null;
}

export interface Step {
  key: string;
  title: string;
  owner: string;
  due: string | null;
  done_at: string | null;
  by: string | null;
}
export interface Checklist {
  id: string;
  employee_id: string;
  employee_name?: string | null;
  kind: string;
  status: string;
  steps: Step[];
  completed_at?: string | null;
}

export interface Opening {
  id: string;
  title: string;
  team: string;
  description: string;
  must_haves: string[];
  salary_min_minor: number;
  salary_max_minor: number;
  currency: string;
  status: string;
  opened_on: string;
  closed_on: string | null;
  hired_employee_id: string | null;
  candidates: Record<string, number>;
}
export interface HiringNumbers {
  open_roles: number;
  candidates_in_pipeline: number;
  pipeline: Record<string, number>;
  avg_days_to_hire: number | null;
  hires: number;
  still_there_at_90_days: number | null;
}
export interface Candidate {
  id: string;
  opening_id: string;
  name: string;
  email: string;
  source: string;
  skills: string[];
  stage: string;
  stage_changed_at: string;
  notes: string;
  interview_at: string | null;
  offer_salary_minor: number | null;
  offer_start_date: string | null;
  reason: string;
  created_at?: string | null;
  decision_id?: string | null;
  offer_waiting?: boolean;
}
export interface OfferAsked {
  decision_id: string | null;
  candidate: Candidate;
}

/** A decision card, as far as this hub reads it. */
export interface Card {
  id: string;
  status: string;
  title: string;
  summary: string;
  if_no: string | null;
  reasons: { code: string; message: string }[];
  can_undo: boolean;
}

export interface Cockpit {
  business: { currency: string; timezone: string; name: string };
  numbers: {
    headcount?: number;
    monthly_payroll_minor?: number;
    off_today?: number;
    hr?: { open_checklists?: number; open_reviews?: number; claims_waiting?: number };
    hiring?: Partial<HiringNumbers>;
  };
}

/** What an id in the address names. */
export interface Found {
  kind: string;
  id: string;
  opening_id?: string;
  employee_id?: string | null;
}
