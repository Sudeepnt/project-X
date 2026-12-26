/** What the server sends about partners' skills (spine/marketplace/api.py). */

export interface Listing {
  id: string;
  key: string;
  title: string;
  description: string;
  module: string;
  country: string | null;
  price_minor: number;
  currency: string;
  status: string;
  live_version: number | null;
  installs: number;
  rating: number | null;
  partner: string | null;
}

export interface Rule {
  key: string;
  title: string;
  authority: string;
  area: string;
  kind: string;
  monthly_day: number | null;
  quarterly_offset_days: number | null;
  yearly: [number, number][];
}

export interface Manifest {
  playbook: string[];
  tools?: string[];
  graded_by: string;
  triggers?: {
    event: string;
    where?: Record<string, string>;
    propose: { action: string; title: string; payload?: Record<string, string>; why_now?: string };
  }[];
  handshake?: string | null;
  compliance_rules?: Partial<Rule>[];
  tests?: unknown[];
}

export interface Waiting extends Listing {
  /** The id of the version to answer, not of the listing. */
  version: number;
  ok: boolean;
  problems: string[];
  manifest: Manifest;
  may_see: { key: string; what: string; details: string[] }[];
  may_do: {
    key: string;
    title: string;
    description: string;
    most: string;
    moves_money: boolean;
    can_be_undone: boolean;
  }[];
}

export interface Owed {
  partner_id: string;
  name: string;
  email: string;
  owed_minor: number;
  currency: string;
  from: string;
  through: string;
}
