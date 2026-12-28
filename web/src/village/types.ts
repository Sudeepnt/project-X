/** The village API, as the backend sends it. */
export interface MemberCard {
  id: string;
  name: string;
  summary: string;
  sells: string[];
  needs: string[];
  regions: string[];
  status: string;
  verified: boolean;
  market_hours: { start: string; end: string; timezone: string };
  paid_deals: number;
  rating: number | null;
}
export interface OwnCard extends MemberCard {
  verification: "unverified" | "pending" | "verified" | "rejected";
  registration_ref: string;
}
export interface Member extends MemberCard {
  plot: number;
  open_now: boolean;
  you: boolean;
}
export type DealStatus = "talking" | "offered" | "agreed" | "signed" | "paid" | "closed" | "cancelled" | "disputed";
export interface MapDeal {
  id: string;
  member_id: string | null;
  peer: string;
  title: string;
  status: DealStatus;
  role: "buyer" | "seller";
  updated_at: string;
}
export interface VillageMap {
  you: OwnCard | null;
  members: Member[];
  deals: MapDeal[];
  joined: number;
  opens_at: number;
  open: boolean;
}
export interface Option {
  member_id: string;
  name: string;
  summary: string;
  sells: string[];
  needs: string[];
  matched: string[];
  paid_deals: number;
  rating: number | null;
  introduced?: boolean;
}
export interface SearchResult {
  id: string;
  mode: "buy" | "sell";
  need: string;
  tags: string[];
  options: Option[];
  recommended: string | null;
  recommendation: string | null;
}
export interface Offer {
  id: string;
  price_minor: number;
  currency: string;
  scope: string;
  deliverables: string[];
  start: string;
  end: string;
  expires_at: string;
  status: "open" | "countered" | "accepted";
  from_role: "buyer" | "seller";
}
export interface DealMessage {
  id: string;
  at: string;
  direction: "in" | "out";
  kind: "message" | "offer" | "system";
  label: string;
  from_agent: boolean;
  body: string;
  offer: Offer | null;
}
export interface Deal {
  id: string;
  ref: string;
  role: "buyer" | "seller";
  peer: string;
  title: string;
  status: DealStatus;
  terms: Offer | null;
  decision_id: string | null;
  rating: number | null;
  dispute: { opened_by: string; reason: string; at: string; resolution?: string; note?: string } | null;
  messages: DealMessage[];
}
export interface Reputation {
  score: number;
  ratings: number;
  disputes: number;
  introductions_made: number;
}
export interface Referral {
  id: string;
  role: "referrer" | "to" | "introduced";
  status: string;
  referrer: string | null;
  to: string | null;
  introduced: string | null;
  note: string | null;
  created_at: string;
}
export interface Mandate {
  topics: string[];
  currency: string;
  sell_floor_minor: number | null;
  buy_ceiling_minor: number | null;
  max_days: number | null;
  never_share: string[];
  outreach_per_day: number;
}

/** Employee side. */
export interface DeskHouse {
  business_id: string;
  name: string;
  role: "primary" | "backup" | null;
  operator: string | null;
  backup: string | null;
  waiting: number;
  in_hand: number;
  oldest_minutes: number;
  urgent: number;
}
export interface QueueItem {
  item_id: string;
  business_id: string;
  business: string | null;
  kind: string;
  pack: string | null;
  /** The kind of work in words ("Content publishing"). What it says stays hidden until someone takes it. */
  about: string | null;
  priority: number;
  status: "open" | "claimed";
  mine: boolean;
  role: "primary" | "backup" | null;
  waiting_minutes: number;
  /** Minutes until it is wanted; below zero when that has passed. Null: no time to meet. */
  due_minutes: number | null;
}
export interface TeamRow {
  operator_id: string;
  display_name: string;
  status: string;
  businesses: number;
  capacity: number;
  done: number;
  returned: number;
  in_hand: number;
  median_minutes_to_finish: number | null;
  median_minutes_waiting: number | null;
  accuracy: number | null;
  hand_minutes: number;
  notes_left: number;
}
export interface DisputeRow {
  ref: string;
  buyer: string | null;
  seller: string | null;
  price_minor: number | null;
  currency: string | null;
  paid: boolean;
}
export interface DeskView {
  me: { name: string | null; operator: boolean; staff: boolean; capacity: number | null };
  houses: DeskHouse[];
  queue: QueueItem[];
  checks?: OwnCard[];
  team?: TeamRow[];
  team_days?: number;
  disputes?: DisputeRow[];
}
