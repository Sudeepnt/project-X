/** What this hub reads from the server. Unknown extra fields and new words are fine. */

/** Every request that waits for a yes carries its card and where the card stands. */
export interface Asked {
  decision_id: string | null;
  decision_status: string | null;
}
export interface Asset {
  id: string;
  kind: string;
  name: string;
  vendor: string;
  cost_minor: number;
  currency: string;
  billing: string;
  renews_on: string | null;
  seats: number | null;
  status: string;
  owner_employee_id: string | null;
  owner_name: string | null;
  owner_left: boolean;
}
export interface Access extends Asked {
  id: string;
  employee_id: string;
  employee_name: string | null;
  employee_status: string | null;
  last_day: string | null;
  system: string;
  status: string;
  granted_at: string | null;
  revoked_at: string | null;
  left_but_still_has_it: boolean;
}
export interface SeatReview extends Asked {
  id: string;
  asset_id: string;
  asset_name: string | null;
  currency: string | null;
  billing: string | null;
  renews_on: string;
  seats_paid: number;
  seats_used: number;
  saving_minor: number;
  status: string;
  new_seats: number | null;
  saved_minor: number | null;
}
export interface Quote {
  vendor: string;
  amount_minor: number;
  note: string;
}
export interface Purchase extends Asked {
  id: string;
  item: string;
  reason: string;
  kind: string;
  currency: string;
  requested_by: string | null;
  created_at: string | null;
  status: string;
  quotes: Quote[];
  chosen: Quote | null;
  bill_id: string | null;
  asset_id: string | null;
}
export interface Purchases {
  items: Purchase[];
  two_quotes_above_minor: number;
  currency: string;
}
export interface Trip extends Asked {
  id: string;
  employee_id: string;
  employee_name: string | null;
  destination: string;
  purpose: string;
  start_date: string;
  end_date: string;
  currency: string;
  status: string;
  budget_minor: number;
  spent_minor: number | null;
}
export interface Doc {
  id: string;
  title: string;
  folder: string;
  date: string;
  keep_until: string | null;
  size: number;
  status: string;
  download: string;
}
export interface Backup {
  id: string;
  status: string;
  files: number;
  size: number;
  made_at: string;
  verified_at: string | null;
}
export interface Person {
  id: string;
  name: string;
  role: string;
  status: string;
}
/** The business itself; `settings` is kept whole because it is saved whole. */
export interface Business {
  id: string;
  currency: string;
  settings: { admin?: { two_quotes_above_minor?: number; weekly_backups?: boolean } & Record<string, unknown> };
}
export interface CockpitNumbers {
  business: { currency: string };
  numbers: {
    admin?: { unused_seat_spend_minor: number; saved_on_seats_minor: number; last_verified_backup: string | null };
  };
}
