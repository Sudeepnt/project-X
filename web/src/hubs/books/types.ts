/** The shapes this hub reads, as the server sends them. Fields may grow; nothing here assumes a closed list. */

export interface Settings {
  invoice_prefix: string;
  payment_terms_days: number;
  tax_name: string;
  tax_rate_bp: number;
  tax_period: string;
  tax_due_day: number;
  dunning_days: number[];
  escalate_after_days: number;
  payment_details: string | null;
  legal_name: string | null;
  address: string | null;
  tax_number: string | null;
  state: string | null;
  service_code: string | null;
}

export interface BankAccount {
  id: string;
  name: string;
  currency: string;
  provider: string;
  last_synced_at: string | null;
}
export interface Accounts {
  items: BankAccount[];
  feeds: string[];
}
export interface Suggestion {
  id: string;
  type: string;
  label: string;
  confidence?: number;
}
export interface BankLine {
  id: string;
  bank_account_id: string;
  posted_on: string;
  amount_minor: number;
  currency: string;
  description: string;
  balance_minor: number | null;
  status: string;
  matched: { type: string; id: string; label?: string | null } | null;
  suggestions: Suggestion[];
}
export interface Choice {
  key: string;
  name: string;
}
/** What comes beside the first page of bank lines. */
export interface LinesFirst {
  counts?: Record<string, number>;
  accounts?: { out: Choice[]; in: Choice[] };
}
export interface UploadResult {
  lines: number;
  new: number;
  matched: number;
  unmatched: number;
}

export interface Checklist {
  period: string;
  ready: boolean;
  checks: Record<string, boolean>;
  unmatched: number;
  bank_balance_minor: number | null;
  book_cash_minor: number;
  difference_minor: number | null;
  draft_invoices: number;
}
export interface Pnl {
  start: string;
  end: string;
  income: Record<string, number>;
  expenses: Record<string, number>;
  total_income_minor: number;
  total_expenses_minor: number;
  net_minor: number;
}
export interface SheetLine {
  code: string;
  name: string;
  kind: string;
  amount_minor: number;
}
export interface BalanceSheet {
  assets_minor: number;
  liabilities_minor: number;
  equity_minor: number;
  balanced: boolean;
  accounts: Record<string, number>;
  lines?: SheetLine[];
  profit_so_far_minor?: number;
}
export interface Close {
  id: string;
  period: string;
  status: string;
  decision_id: string | null;
  days_to_close: number | null;
  report?: { profit_and_loss?: Pnl };
}

export interface Bill {
  id: string;
  supplier: string;
  category: string;
  currency: string;
  amount_minor: number;
  due_date: string;
  status: string;
  decision_id: string | null;
  notes?: string;
  paid_at?: string | null;
  created_at?: string | null;
}
export interface BillKind {
  key: string;
  label: string;
}

export interface TaxReturn {
  id: string;
  period_start: string;
  period_end: string;
  due_date: string;
  tax_name: string;
  output_tax_minor: number;
  currency: string;
  status: string;
  reference: string | null;
  decision_id?: string | null;
  filed_at?: string | null;
}

export interface Runway {
  cash_minor: number;
  monthly_burn_minor: number;
  months: number | null;
}
export interface Week {
  week_start: string;
  inflow: number;
  outflow: number;
  closing: number;
}
export interface Forecast {
  made_on: string;
  currency: string;
  start_cash_minor: number;
  customers_pay_days_late: number;
  usual_monthly_spend_minor: number;
  weeks: Week[];
  lowest_minor: number;
  lowest_week: string;
  runs_out: boolean;
  past_error_bp: number | null;
}

export interface PlanLine {
  account: string;
  code: string;
  kind?: string;
  budget_minor: number;
  actual_minor: number;
  variance_minor: number;
}
export interface Plan {
  period: string;
  currency?: string;
  lines: PlanLine[];
  accounts?: { code: string; name: string; kind: string }[];
}
export interface MonthlyReport {
  period: string;
  currency: string;
  closed?: boolean;
  profit_and_loss: Pnl;
  previous_month: Pnl;
  balance_sheet: BalanceSheet;
  runway: Runway;
  receivables_by_age: Record<string, number>;
  budget_variance: PlanLine[];
}

export interface InvestorUpdate {
  id: string;
  period: string;
  status: string;
  subject?: string;
  text: string;
  recipients: number;
  decision_id: string | null;
  sent_at?: string | null;
}
export interface RoomDocument {
  id: string;
  folder: string;
  title: string;
  source: string;
}
export interface RoomLink {
  id: string;
  label: string;
  folders: string[];
  expires_at: string;
  revoked: boolean;
  views: number;
  url?: string | null;
}
export interface Room {
  documents: RoomDocument[];
  links: RoomLink[];
}

export interface AppProblem {
  id: string;
  kind: string;
  what: string;
  why: string;
  in_the_app: boolean;
}
export interface AppOption {
  id: string;
  name: string;
  percent?: number;
}
export interface AccountingApp {
  app: string | null;
  title?: string;
  company?: string | null;
  active: boolean;
  since?: string | null;
  chosen?: { sales?: string | null; deposit?: string | null; taxes?: Record<string, string> };
  last_run_at?: string | null;
  last_error?: string | null;
  copied?: Record<string, number>;
  problems?: AppProblem[];
  by_hand?: string[];
  missing?: string[];
  options?: { companies?: (string | AppOption)[]; sales?: AppOption[]; deposit?: AppOption[]; taxes?: AppOption[] };
}
/** One app from Tools, as far as this hub needs it. */
export interface ToolApp {
  key: string;
  title: string;
  category: string;
  connections: { id: string; account: string | null; status: string }[];
}
