/** The shapes this hub reads. The server may send more than is listed here; nothing breaks when it does. */

export interface Review {
  id: string;
  platform: string;
  rating: number;
  text: string;
  author: string;
  url: string | null;
  reviewed_at: string | null;
  reply: string | null;
  replied_at: string | null;
  /** answered | to_paste | waiting | by_hand | sending | failed | unanswered */
  answer: string;
  draft: string | null;
  decision_id: string | null;
}
export interface ReviewNumbers {
  days: number;
  average: number | null;
  count: number;
  unhappy: number;
  by_stars: { stars: number; count: number }[];
  need_you: number;
  all: number;
}
export interface Asked {
  id: string;
  contact_id: string;
  name: string | null;
  reason: string;
  status: string;
  decision_id: string | null;
  asked_at: string | null;
}
export interface Settings {
  review_link: string;
  founder: { name: string; role: string; story: string; topics: string[] };
  podcast: { title: string; description: string; language: string };
}
export interface Spike {
  id: string;
  detected_at: string;
  signals: Record<string, number>;
  baseline: number;
  status: string;
  resolved_at: string | null;
  paused_accounts: number;
}

export interface Journalist {
  id: string;
  name: string;
  outlet: string;
  email: string;
  beats: string[];
  last_pitched_at: string | null;
  do_not_pitch: boolean;
}
export interface Pitch {
  id: string;
  journalist_id: string;
  journalist: string | null;
  outlet: string | null;
  email: string | null;
  body: string;
  status: string;
  decision_id: string | null;
}
export interface Story {
  id: string;
  headline: string;
  angle: string;
  keywords: string[];
  created_at: string | null;
  pitches: Pitch[];
}
export interface Coverage {
  id: string;
  outlet: string;
  title: string;
  url: string;
  published_on: string;
  enquiries: number;
}
export interface Talk {
  id: string;
  event: string;
  url: string | null;
  status: string;
  cfp_deadline: string | null;
  event_date: string | null;
}

export interface Episode {
  id: string;
  number: number;
  title: string;
  guest: string;
  status: string;
  audio_url: string | null;
  duration_s: number | null;
  transcript: string | null;
  notes: string | null;
  chapters: { at: number; title: string }[];
  published_at: string | null;
  decision_id: string | null;
  decision_status: string | null;
}
export interface OwnEvent {
  id: string;
  title: string;
  kind: string;
  starts_at: string;
  status: string;
  where: string | null;
  recording_url: string | null;
  capacity: number | null;
  signup_url: string;
  registered: number;
  attended: number;
}
export interface Guest {
  contact_id: string;
  name: string | null;
  email: string | null;
  attended: boolean | null;
}
export type EventDetail = OwnEvent & { guests: Guest[] };

export interface Found {
  score: number | null;
  checks: { check: string; ok: boolean; fix: string | null }[];
  at: string | null;
  files?: { pages: string; rules: string; summary: string; facts: string };
}
export interface Economics {
  window_days: number;
  currency: string;
  ad_spend_minor: number;
  customers_won: number;
  paid_customers_won: number;
  cost_to_win_blended_minor: number | null;
  cost_to_win_paid_minor: number | null;
  months_to_earn_back: { retainer_months: number | null; one_time: string | null };
  notes: string[];
}
export interface Idea {
  key: string;
  name: string;
  category: string;
  goals: string[];
  choose_when: string;
  strategies: string[];
  runs: string;
  tier: string;
  channels: string[];
  frequency: Record<string, number>;
  metrics: string[];
  steps: string[];
  paid: boolean;
  approval_note: string | null;
}
export interface ContentMeta {
  hooks: { key: string; label: string; pattern: string; example: string }[];
  moments: { date: string; name: string; kind: string }[];
}

export interface Setting {
  path: string;
  label: string;
  type: string;
  hint: string;
  minimum: number | null;
  maximum: number | null;
  choices: string[];
  value: unknown;
}
export interface Need {
  kind: string;
  label: string;
  required: boolean;
  why: string;
  connected: string[];
}
export interface Ability {
  key: string;
  title: string;
  summary: string;
  does: string[];
  enabled: boolean;
  can_turn_off: boolean;
  status: string;
  missing: string[];
  settings: Setting[];
  needs: Need[];
  endpoints: string[];
}

export interface Picture {
  url?: string;
  kind?: string;
  alt_text?: string | null;
}
export interface Version {
  id: string;
  platform: string;
  platform_label: string;
  format: string;
  format_label: string;
  text: string;
  media: Picture[];
  status: string;
}
export interface PostIdea {
  id: string;
  title: string;
  status: string;
  decision_id: string | null;
  variants?: Version[];
}
export interface SentPost {
  id: string;
  content_id: string;
  platform: string;
  scheduled_at: string | null;
  last_error: string | null;
  outcome_unknown?: boolean;
}
export interface Account {
  id: string;
  platform: string;
  name: string | null;
  handle: string | null;
  status: string;
  settings: Record<string, unknown>;
}
export interface Platform {
  key: string;
  label: string;
  accounts: Account[];
}
export interface Decision {
  id: string;
  title: string;
  summary: string;
  /** "manual_task" when the owner keeps this at "draft only": a person does it, then says so. */
  kind: string;
  status: string;
}
