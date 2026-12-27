/** The shapes this hub reads from the server. Kept here so a new field or status is one place to look. */

export interface Line {
  description: string;
  quantity: number;
  unit_minor: number;
  amount_minor: number;
}

export interface TaxLine {
  name: string;
  minor: number;
  rate_bp: number;
}

export interface Party {
  name?: string | null;
  address?: string | null;
  state?: string | null;
  country?: string | null;
  tax_number?: string | null;
  service_code?: string | null;
}

export interface Invoice {
  id: string;
  number: string;
  contact_id: string | null;
  customer_name: string | null;
  currency: string;
  lines: Line[];
  subtotal_minor: number;
  tax_rate_bp: number;
  tax_minor: number;
  total_minor: number;
  paid_minor: number;
  credited_minor: number;
  issue_date: string | null;
  due_date: string | null;
  status: string;
  reminders_sent: number[];
  escalated: boolean;
  place_of_supply: string | null;
  tax_lines: TaxLine[];
  parties: { buyer?: Party; seller?: Party };
  /** The card waiting for a yes before it is sent; null when none waits. */
  decision_id: string | null;
  notes: string;
  source: string;
  created_at: string;
  paid_at: string | null;
}

export interface InvoiceWhole extends Invoice {
  credit_notes: CreditNote[];
  payments: Payment[];
  quote: { id: string; number: string } | null;
  /** The most a new credit may be; 0 when none can be given. */
  can_credit_minor: number;
}

export interface Quote {
  id: string;
  number: string;
  contact_id: string | null;
  customer_name: string | null;
  currency: string;
  lines: Line[];
  subtotal_minor: number;
  tax_minor: number;
  total_minor: number;
  valid_until: string;
  status: string;
  invoice_id: string | null;
  invoice_number: string | null;
  decision_id: string | null;
  notes: string;
  created_at: string;
  answered_at: string | null;
  decline_reason: string | null;
  /** The page the customer opens. Null until the quote has gone out. */
  customer_url: string | null;
}

export interface CreditNote {
  id: string;
  number: string;
  invoice_id: string;
  invoice_number: string | null;
  customer_name: string | null;
  amount_minor: number;
  currency: string;
  status: string;
  credited_minor: number;
  refund_minor: number;
  reason: string;
  created_at: string;
  decision_id: string | null;
  refund_decision_id: string | null;
}

export interface Payment {
  id: string;
  contact_id: string | null;
  customer_name: string | null;
  provider: string;
  external_id: string;
  amount_minor: number;
  currency: string;
  kind: string;
  status: string;
  paid_at: string;
  description: string | null;
  invoice_id: string | null;
  invoice_number: string | null;
}

export interface Plan {
  id: string;
  name: string;
  amount_minor: number;
  currency: string;
  interval: string;
  active: boolean;
  subscribe_url: string;
}

export interface Subscription {
  id: string;
  plan_id: string | null;
  plan_name: string | null;
  contact_id: string | null;
  customer_name: string | null;
  status: string;
  provider: string;
  current_period_end: string | null;
  amount_minor: number | null;
  currency: string | null;
  interval: string | null;
  started_at: string;
}

export interface Meter {
  id: string;
  key: string;
  name: string;
  unit: string;
  unit_price_minor: number;
  included_units: number;
  currency: string;
  status: string;
  used_this_month: number;
}

export interface UsageRow {
  meter_id: string;
  meter_name: string;
  unit: string;
  contact_id: string;
  customer_name: string | null;
  quantity: number;
  included_units: number;
  billable_units: number;
  amount_minor: number;
  currency: string;
  last_on: string;
}

export interface UsageMonth {
  month: string;
  previous_month: string;
  next_month: string;
  is_current: boolean;
  starts_on: string;
  invoiced_on: string;
  items: UsageRow[];
  more: boolean;
}

export interface Totals {
  currency: string;
  owed_minor: number;
  overdue_minor: number;
  received_month_minor: number;
  open_invoices: number;
}

export interface Receivables {
  currency: string;
  totals: Totals[];
  waiting_for_yes: number;
  draft_invoices: number;
  takes_online_payments: boolean;
  says_how_to_pay: boolean;
  tax_name: string;
  tax_rate_bp: number;
  payment_terms_days: number;
}

export interface Billing {
  contact_id: string;
  legal_name: string | null;
  address: string;
  country: string | null;
  tax_number: string | null;
  state: string | null;
  state_name: string | null;
  form: { tax_number_label: string; tax_number_hint: string; states: { code: string; name: string }[] };
}

export interface Contact {
  id: string;
  name: string | null;
  company: string | null;
  email: string | null;
  handles?: Record<string, string>;
}

export interface RecordKind {
  kind: string;
  id: string;
  invoice_id: string | null;
}
