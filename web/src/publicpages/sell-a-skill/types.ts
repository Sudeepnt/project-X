/** What the server sends and takes for partners (spine/marketplace/api.py and kit.py). */

export interface Trigger {
  event: string;
  where?: Record<string, string>;
  propose: { action: string; title: string; payload?: Record<string, string>; why_now?: string };
}

export interface Rule {
  key: string;
  title: string;
  authority?: string;
  area?: string;
  kind?: string;
  monthly_day?: number | null;
  quarterly_offset_days?: number | null;
  yearly?: [number, number][];
}

export interface Case {
  event: string;
  data: Record<string, unknown>;
  expect: string | null;
}

export interface Manifest {
  key: string;
  title: string;
  description?: string;
  module: string;
  loop: string;
  playbook: string[];
  tools?: string[];
  graded_by: string;
  proofs: { event: string; where?: Record<string, string> }[];
  triggers?: Trigger[];
  country?: string | null;
  handshake?: string | null;
  compliance_rules?: Rule[];
  tests?: Case[];
}

export interface Version {
  id: string;
  version: number;
  status: string;
  ok: boolean;
  problems: string[];
  review_note: string;
  price_minor: number;
}

export interface Listing {
  id: string;
  key: string;
  title: string;
  description: string;
  country: string | null;
  price_minor: number;
  currency: string;
  status: string;
  live_version: number | null;
  installs: number;
  rating: number | null;
  versions: Version[];
  manifest: Partial<Manifest>;
}

export interface Mine {
  partner: { id: string; name: string; slug: string; share_bp: number; status: string };
  listings: Listing[];
  earnings: { currency: string; owed_minor: number; months: Month[] };
}

export interface Month {
  /** "2026-12" */
  period: string;
  amount_minor: number;
  owed_minor: number;
  businesses: number;
  paid_at: string | null;
}

export interface Kit {
  schema: unknown;
  departments: { key: string; title: string }[];
  loops: string[];
  events: Record<string, { description: string; fields: string[] }>;
  actions: Record<string, { title: string; module: string; most: string }>;
  professionals: string[];
}

export interface Checked {
  ok: boolean;
  problems: string[];
  tests: { case: number; event: string; passed: boolean }[];
}
