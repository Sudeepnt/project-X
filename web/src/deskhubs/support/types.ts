import type { Line, Request } from "@/hubs/ask-us/types";

export const DESK_SUPPORT = "/api/v1/bench/support";

export interface Asked extends Request {
  business_id: string;
  business: string;
  waiting_minutes: number | null;
  late: boolean;
  mine: boolean;
  taken: boolean;
}

/** How one client's own customers are being served, in numbers. Never their words. */
export interface Served {
  business_id: string;
  name: string;
  practice: boolean;
  my_role: string | null;
  open: number;
  late: number;
  oldest_minutes: number | null;
  next_due_minutes: number | null;
  solved_week: number;
  with_us: number;
}

export interface Desk {
  asks: Asked[];
  customers: Served[];
  totals: { to_answer: number; late: number; customers_waiting: number; customers_late: number; with_us: number };
  businesses: number;
  read: number;
  late_after_hours: number;
}

export interface OneAsk extends Request {
  business_id: string;
  business: string;
  asked_by_name: string;
  waiting_minutes: number | null;
  mine: boolean;
  taken_by: string | null;
  messages: Line[];
}
