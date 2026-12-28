/** The shapes this hub reads. Every status and kind is a plain string: the server may grow new ones. */

export interface Question {
  id: string;
  number: number | null;
  status: string;
  kind: string;
  priority: string;
  contact_id: string | null;
  customer_name?: string | null;
  subject: string;
  body: string;
  channel: string;
  sentiment: string;
  summary: string;
  sla_due_at: string | null;
  first_response_at: string | null;
  solved_at: string | null;
  waiting_since: string | null;
  last_message_at: string | null;
  reply_draft: string | null;
  decision_id: string | null;
  product_item_id: string | null;
  article_id?: string | null;
  assignee_id: string | null;
  csat: number | null;
  created_at?: string | null;
  with_projectx?: boolean;
}

export interface Message {
  id: string;
  direction: string;
  author: string;
  author_name: string;
  user_id: string | null;
  body: string;
  channel: string;
  state: string;
  decision_id: string | null;
  at: string | null;
}

export interface Customer {
  id: string;
  name: string | null;
  email: string | null;
  company: string | null;
  stage: string;
  lifetime_value_minor: number;
  since: string | null;
}

/** One question with everything its page shows. */
export interface FullQuestion extends Question {
  customer: Customer | null;
  earlier: { id: string; number: number | null; subject: string; status: string; created_at: string | null }[];
  messages: Message[];
  article: { id: string; title: string } | null;
  /** A drafted answer waits for a yes. */
  draft_waits: boolean;
  /** Our people have it. */
  with_us: { item_id: string; in_hand: boolean; always: boolean } | null;
  /** Our people gave it back, and why. */
  returned: string | null;
  always_ours: boolean;
  customer_link: string | null;
}

export interface Listed {
  items: Question[];
  counts: { open: number; waiting: number; late: number; mine: number };
}

export interface Numbers {
  days: number;
  came_in: number;
  solved: number;
  open: number;
  waiting: number;
  late: number;
  first_reply_minutes: number | null;
  solve_hours: number | null;
  happiness: number | null;
  rated: number;
  about: { key: string; count: number }[];
  came_by: { key: string; count: number }[];
  answered_by: { key: string; count: number }[];
  weeks: { week: string; came_in: number; solved: number }[];
}

export interface Setup {
  help_page: boolean;
  help_page_url: string;
  welcome: string;
  sign_off: string;
  reply_hours: { urgent: number; high: number; normal: number; low: number };
  close_after_days: number;
  mailbox: string | null;
  published_articles: number;
  who: { to: string; assignee_id: string | null };
}

export interface Article {
  id: string;
  title: string;
  body: string;
  published: boolean;
  updated_at?: string | null;
}

export interface Gap {
  id: string;
  topic: string;
  tickets: number;
  status: string;
  article_id: string | null;
  decision_id?: string | null;
}

export interface Member {
  user_id: string;
  name: string;
  role: string;
}

export interface Found {
  kind: string;
  id: string;
}
