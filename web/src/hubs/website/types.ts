/** The shapes this hub reads. The server may add fields, kinds and statuses: everything unknown is tolerated. */

export interface Item {
  title: string;
  text?: string;
  price?: string;
}
export interface SectionData {
  type: string;
  title?: string;
  text?: string;
  button?: string;
  items?: Item[];
}
export interface PageData {
  slug: string;
  title: string;
  /** What a search engine shows under the page's name. Left out, its first words are used. */
  description?: string;
  sections: SectionData[];
}

export interface DnsRecord {
  type: string;
  name: string;
  value: string;
  why?: string;
}
export interface Domain {
  id: string;
  hostname: string;
  status: string;
  primary: boolean;
  checked_at: string | null;
  last_error: string | null;
  dns_records: DnsRecord[];
}

export interface Site {
  id: string;
  name: string;
  way: string;
  theme: string;
  themes: Record<string, string>;
  status: string;
  version: number;
  pages: PageData[];
  custom_css?: string;
  settings?: {
    logo?: string;
    address?: string;
    email?: string;
    phone?: string;
    primary?: string;
    advanced?: { brief?: string; built_at?: string };
  };
  published_at: string | null;
  preview_url: string | null;
  live_url: string | null;
  desk_request_id: string | null;
  domains: Domain[];
  warnings?: string[];
  live?: { on?: boolean; ready?: boolean };
  pending_decision_id?: string | null;
}

export interface WayOption {
  way: string;
  title: string;
  what_you_get: string;
  cost: string;
  time: string;
  cost_usd: [number, number] | null;
  free: boolean;
  suggested: boolean;
}
export interface Ways {
  notes?: string;
  options: WayOption[];
}
export interface SitesAnswer {
  items: Site[];
  ways?: Ways;
  /** The looks a new website can start in: key and plain name. */
  themes?: Record<string, string>;
}

/** What a call that may need a yes answers with. */
export interface Outcome {
  status: string;
  decision_id: string | null;
}

/* ------------------------------------------------------------------ the living site */

export interface Wording {
  id?: string;
  text: string;
  button: string;
}
export interface Nudge {
  key: string;
  title: string;
  what: string;
  where: string;
  who: string;
  on: boolean;
  has_words: boolean;
  has_line: boolean;
  has_button: boolean;
  placeholders: string[];
  at_most?: { visits: number | null; pages_per_visit: number | null } | null;
  draft: Wording[] | null;
  approved: Wording[] | null;
  status: string;
  fact?: { name: string; proved: boolean; value: string | null; say: string | null } | null;
}
export interface LiveState {
  site_id: string;
  on: boolean;
  ready: boolean;
  state: string;
  say: string;
  settings: {
    consent: string;
    asks_first: boolean;
    consent_say: string;
    retention_days: number;
    holdout_percent: number;
  };
  limits: {
    retention_days: [number, number];
    holdout_percent: [number, number];
    wordings: number;
    line: number;
    button: number;
  };
  nudges: Nudge[];
  words_changed: boolean;
  pending_decision_id: string | null;
  always_says: { key: string; text: string }[];
  decision?: Outcome | null;
}

export interface PreviewChange {
  nudge: string;
  slot: string;
  text: string;
  button: string;
  title: string;
  what: string;
  where: string;
}
export interface Preview {
  as: string;
  who: string;
  choices: { as: string; who: string }[];
  page: string;
  offer: string | null;
  words: string;
  changes: PreviewChange[];
  say: string | null;
}

export interface LineCount {
  key: string;
  variant: string;
  title: string;
  shown: number;
  clicks: number;
  hidden: number;
  enquiries_after_seeing: number;
  enquiries_after_click: number;
  rate: number | null;
}
export interface Side {
  visitors: number;
  enquiries: number;
  rate: number | null;
}
export interface Numbers {
  days: number;
  since: string;
  until: string;
  totals: {
    views: number;
    visitors: number;
    visits: number;
    returning: number;
    enquiries: number;
    enquiries_from_remembered: number;
    enquiries_from_returning: number;
  };
  by_day: { day: string; views: number; visitors: number; returning: number; enquiries: number }[];
  pages: { slug: string; title: string; views: number }[];
  interests: { offer: string; name: string; visitors: number; enquiries: number; asked_about: number }[];
  lines: LineCount[];
  compare: { living: Side; plain: Side; enough: boolean; say: string | null };
  consent: { asked: number; yes: number; no: number; forgot: number };
  remembered_now: number;
  known_now: number;
}

export interface Writer {
  contact_id: string;
  name: string | null;
  email: string | null;
  stage: string | null;
  visits: number;
  last_seen_at: string | null;
  enquired_at: string | null;
  looked_at: string[];
}
export interface Remembered {
  contact_id: string;
  remembered: boolean;
  say: string | null;
  browsers: number;
  visits: number;
  views: number;
  first_seen_at: string | null;
  last_seen_at: string | null;
  enquired_at: string | null;
  pages: { slug: string; title: string; views: number }[];
  offers: { offer: string; name: string; last_at: string | null; closely: boolean }[];
  lines_seen: { key: string; title: string }[];
  came_from: Record<string, string> | null;
}

/* ------------------------------------------------------------------ what the business sells */

export interface Offer {
  id: string;
  key: string;
  name: string;
  kind: string;
  description: string | null;
  price_text: string | null;
  price_minor: number | null;
  currency: string | null;
  buy: string;
  buy_url: string | null;
  source: string;
  active: boolean;
}
export interface OffersAnswer {
  items: Offer[];
  buy: { key: string; label: string }[];
  kinds: string[];
}

/* ------------------------------------------------------------------ messages, campaign pages, short links */

export interface Contact {
  id: string;
  email: string | null;
  name: string | null;
  stage: string | null;
  attributes?: { website_message?: string; website_about?: string };
  created_at: string;
  last_activity_at?: string | null;
}

export interface Variant {
  id: string;
  key: string;
  weight: number;
  content: {
    headline?: string;
    subheadline?: string;
    bullets?: string[];
    cta_label?: string;
    thank_you?: string;
    [more: string]: unknown;
  };
  views: number;
  conversions: number;
  conversion_rate: number | null;
}
export interface Campaign {
  id: string;
  slug: string;
  title: string;
  kind: string;
  status: string;
  settings: {
    fields?: string[];
    consent_text?: string;
    double_opt_in?: boolean;
    stage_on_submit?: string;
    redirect_url?: string;
  };
  public_url: string;
  views: number;
  submissions: number;
  conversion_rate: number | null;
  published_at: string | null;
  variants: Variant[];
  experiment: { leader?: string | null; status?: string; min_views_per_variant?: number } | null;
}
export interface ShortLink {
  id: string;
  short_url: string;
  destination: string;
  label: string | null;
  platform: string | null;
  clicks: number;
  created_at: string;
}

export interface Visibility {
  score: number | null;
  checks: { check: string; ok: boolean; fix: string | null }[];
  at?: string | null;
}

export interface DeskRequest {
  id: string;
  title: string;
  status: string;
  quote?: { amount_minor?: number; currency?: string; note?: string } | null;
  professional?: string | null;
}
