/** What the desk reads about posting. Kinds, counts and times only: the server never sends a post's words here. */
export const POSTS = "/api/v1/bench/posts";

export interface StuckPost {
  post_id: string;
  platform: string;
  platform_label: string;
  at: string | null;
  why: string;
  /** It may already be out: only the client can look. */
  unsure: boolean;
  can_retry: boolean;
}
export interface ClientPosts {
  business_id: string;
  name: string;
  practice: boolean;
  my_role: string | null;
  timezone: string;
  today: { out: number; to_go: number };
  next_at: string | null;
  week_ahead: number;
  last_out_at: string | null;
  to_approve: number;
  oldest_minutes: number | null;
  by_hand: number;
  connected: string[];
  reconnect: string[];
  failed: StuckPost[];
  failed_total: number;
  /** The one thing to look at first: "failed", "reconnect", "answer", "quiet", or nothing. */
  needs: string | null;
}
export interface PlatformSetup {
  key: string;
  label: string;
  ready: boolean;
  how: "one_click" | "their_key" | "by_hand";
  settings: string[];
  address: string | null;
  made_at: string | null;
  their_rules: string;
  review: string;
}
