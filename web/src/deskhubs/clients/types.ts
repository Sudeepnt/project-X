/** What the server sends for the businesses we look after (spine/bench/clients.py). */

import type { Included } from "@/lib/checks";

export interface Person {
  name: string;
  away: boolean;
  /** Only staff get it: they choose people by it. */
  operator_id?: string;
}

interface Head {
  business_id: string;
  name: string;
  plan: string;
  plan_name: string;
  country: string | null;
  practice: boolean;
  since: string;
  my_role: string | null;
  primary: Person | null;
  backup: Person | null;
}

export interface ClientRow extends Head {
  waiting: number;
  in_hand: number;
  oldest_minutes: number | null;
  done_lately: number;
}

export interface Work {
  for: string;
  kind: string;
  work: string | null;
  count: number;
  oldest_minutes: number;
}

export interface Done {
  by: string | null;
  kind: string;
  work: string | null;
  count: number;
}

export interface Due {
  kind: string;
  day: string;
  at: string | null;
  late: boolean;
}

export interface WalletEntry {
  id: string;
  kind: string;
  amount_minor: number;
  balance_after: number;
  note: string;
  at: string;
}

export interface HelpWallet {
  state: string;
  currency?: string;
  balance_minor?: number;
  held_minor?: number;
  available_minor?: number;
  touch_price_minor?: number;
  touches_left?: number | null;
  included?: Included;
  entries?: WalletEntry[];
}

export interface Client extends Head {
  staff: boolean;
  done_days: number;
  waiting: Work[];
  done_lately: Done[];
  last_activity_at: string | null;
  dates: Due[];
  dates_total: number;
  wallet: HelpWallet;
}

export interface Operator {
  operator_id: string;
  display_name: string;
  status: string;
  businesses: number;
  capacity: number;
}
