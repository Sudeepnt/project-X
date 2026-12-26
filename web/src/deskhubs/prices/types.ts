/** What the server sends about tests of our own plan prices (spine/billing/pricing_test.py). */

export interface Arm {
  name: string;
  price_usd_month: number;
  visitors: number;
  subscribed: number;
  conversion: number;
  revenue_per_visitor_usd: number;
  chance_best: number;
  charges_this_price: boolean;
}

export interface PriceTest {
  test_id: string;
  plan: string;
  status: string;
  started_at: string;
  concluded_at: string | null;
  needed_per_price: number;
  arms: Arm[];
  ready: boolean;
  winner: string | null;
  applied: boolean;
}

export interface Plan {
  key: string;
  name: string;
  price_usd_month: number;
  paying_now: number;
}

export interface Tests {
  items: PriceTest[];
  plans: Plan[];
}
