/** The shapes this hub reads. The server may add fields and new words at any time; nothing here assumes it won't. */

export interface Contract {
  id: string;
  kind: string;
  title: string;
  counterparty: string;
  status: string;
  value_minor: number;
  currency: string;
  start_date: string | null;
  end_date: string | null;
  auto_renews: boolean;
  notice_days: number;
  decision_id: string | null;
  body: string;
  created_at?: string | null;
  signed_at?: string | null;
  contact_id?: string | null;
  deal_id?: string | null;
  employee_id?: string | null;
}

export interface Obligation {
  id: string;
  contract_id: string;
  contract_title?: string | null;
  kind: string;
  text: string;
  evidence: string;
  due_date: string;
}

export interface ClauseCheck {
  clause: string;
  title: string;
  verdict: string;
  closeness: number;
}

export interface Version {
  id: string;
  version: number;
  author: string;
  status: string;
  diff: string[];
  review: ClauseCheck[];
  body?: string | null;
  created_at?: string | null;
}

export interface Signer {
  name: string;
  email: string;
  signed_name: string | null;
  signed_at: string | null;
  ip: string | null;
}

export interface SignatureRequest {
  request_id: string;
  status: string;
  sha256: string;
  provider: string;
  decision_id?: string | null;
  created_at?: string | null;
  completed_at?: string | null;
  signers: Signer[];
}

export interface Clause {
  key: string;
  title: string;
  preferred: string;
  acceptable: string[];
  must_have: boolean;
}

export interface IpAsset {
  id: string;
  kind: string;
  name: string;
  number: string;
  jurisdiction: string;
  classes?: (number | string)[];
  status: string;
  renewal_due: string | null;
  renewal_decision_id: string | null;
}

export interface Policy {
  kind: string;
  version: number | null;
  published_at: string | null;
  body: string | null;
  url: string;
}
export interface Policies {
  items: Policy[];
  note?: string;
  contact_email?: string | null;
}

export interface LegalSettings {
  standard_access: string[];
  contract_min_value_minor: number;
  renewal_notice_days: number;
  templates: Record<string, string>;
  default_templates?: Record<string, string>;
  template_blanks?: Record<string, string>;
  note?: string;
}

export interface CalendarItem {
  id: string;
  rule_key: string;
  title: string;
  authority: string;
  area: string;
  kind: string;
  period: string;
  due_date: string;
  status: string;
  professional: string | null;
  decision_id: string | null;
  reference: string | null;
  filed_at?: string | null;
}
export interface Calendar {
  country: string | null;
  starter_rules: string[];
  note: string;
  items: CalendarItem[];
}

export interface RuleWhen {
  monthly_day: number | null;
  quarterly_offset_days: number | null;
  yearly: [number, number][];
}
export interface StarterRule extends RuleWhen {
  key: string;
  title: string;
  authority: string;
  area: string;
  kind: string;
  professional: string | null;
  off: boolean;
}
export interface OwnRule extends RuleWhen {
  id: string;
  key: string;
  title: string;
  authority: string;
  area: string;
  kind: string;
  lead_days: number;
}
export interface Rules {
  country: string | null;
  note: string;
  starter: StarterRule[];
  own: OwnRule[];
  disabled_rules: string[];
}

export interface Licence {
  id: string;
  name: string;
  number: string;
  authority: string;
  expires_on: string;
  lead_days?: number;
  status: string;
}

export interface AuditPack {
  id: string;
  period_start?: string;
  period_end?: string;
  created_at?: string | null;
  contents: Record<string, number>;
  download: string;
}

export interface DataRequest {
  id: string;
  kind: string;
  contact_id: string | null;
  source: string;
  status: string;
  confirmation_code: string;
  requested_at: string;
  completed_at: string | null;
  result: { download_url?: string; expires_in_days?: number; erased?: boolean; note?: string } | null;
}

/** The numbers above the tabs (from the cockpit's own count). */
export interface CockpitNumbers {
  business?: { currency?: string; name?: string };
  numbers?: {
    active_contracts?: number;
    contracts_ending_60d?: number;
    unsigned_contracts?: number;
    compliance?: { due_now?: number; missed?: number };
  };
}

export interface Card {
  id: string;
  status: string;
  kind?: string;
}
