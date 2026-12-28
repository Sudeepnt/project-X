/** The shapes the cockpit reads. Every field the server might not send is optional: a tolerant reader. */
import type { BriefingItem, Decision } from "@/lib/types";

export interface CockpitData {
  business: { id: string; name: string; timezone: string; currency: string; practice_mode: boolean };
  user: { name: string };
  /** Set when this person sees only some departments. */
  areas?: string[] | null;
  three_numbers?: {
    revenue_minor?: number | null;
    profit_minor?: number | null;
    churn_rate?: number | null;
    currency?: string;
    period?: string;
  } | null;
  inputs?: {
    loops_closed_7d?: number;
    founder_override_rate_30d?: number;
    compute_within_rule?: boolean;
    compute_rule?: string;
  } | null;
  numbers: Record<string, unknown>;
  briefing: BriefingItem[];
  /** The meeting under way, or the next one today. */
  next_meeting?: { id: string; title: string; starts_at: string; ends_at: string; now: boolean } | null;
  decisions: { count: number; with_projectx?: number; items: Decision[] };
}

export interface AgendaItem {
  rank: number;
  key: string;
  owner: string;
  owner_role?: string;
  title: string;
  why?: string;
  needs_founder?: boolean;
  decision_ids?: string[];
  carried_weeks?: number;
}
export interface Agenda {
  week?: string;
  headline?: string;
  items: AgendaItem[];
}

export interface Department {
  module: string;
  title: string;
  executive?: string;
  status: string;
  why?: string[];
  decisions_waiting?: { count: number; oldest_days?: number };
  open_incidents?: number;
}

export interface Deadline {
  date: string;
  days_left: number;
  overdue?: boolean;
  kind: string;
  department?: string;
  title: string;
  entity?: { kind: string; id: string };
  amount_minor?: number;
  currency?: string;
}
export interface Deadlines {
  overdue?: number;
  total?: number;
  items: Deadline[];
}
