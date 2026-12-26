/** Plain words for what the server sends. A word nobody has listed here still reads as words. */
import { sentence } from "@/lib/format";

export type Tone = "neutral" | "accent" | "good" | "warning" | "critical";

/** What a founder calls each kind of thing, one and many, where the server's own word is trade talk. */
const CALLED: Record<string, [one: string, many: string]> = {
  client: ["Customer", "Customers"],
  person: ["Person", "People you know"],
  project: ["Job", "Jobs"],
  ticket: ["Customer question", "Customer questions"],
  expense: ["Bill or expense", "Bills and expenses"],
  vendor: ["Supplier", "Suppliers"],
  obligation: ["Promise in a contract", "Promises in contracts"],
  rule: ["Rule for the AI", "Rules for the AI"],
  usage_meter: ["Charge by use", "Charges by use"],
  journal_entry: ["Line in the books", "Lines in the books"],
  month_close: ["Month end", "Month ends"],
  data_room_document: ["Document for investors", "Documents for investors"],
  job_margin: ["What a job earned", "What each job earned"],
  customer_health: ["How a customer is doing", "How customers are doing"],
  customer_onboarding: ["Customer getting started", "Customers getting started"],
  article_gap: ["Missing help article", "Missing help articles"],
  clause: ["Standard wording", "Standard wording"],
  compliance_item: ["Deadline", "Deadlines"],
  audit_bundle: ["Records for your auditor", "Records for your auditor"],
  ip_asset: ["Trademark or domain", "Trademarks and domains"],
  seat_review: ["Check of paid seats", "Checks of paid seats"],
  access: ["Account someone has", "Accounts people have"],
  hygiene_issue: ["Sales reminder", "Sales reminders"],
  outreach: ["First email", "First emails"],
  lead_research: ["Notes on a lead", "Notes on leads"],
  meeting_prep: ["Meeting brief", "Meeting briefs"],
  meeting_note: ["Meeting notes", "Meeting notes"],
  playbook: ["Set of lessons", "Sets of lessons"],
  objective: ["Target", "Targets"],
  demand_check: ["Idea test", "Idea tests"],
  product_item: ["Idea or problem", "Ideas and problems"],
  monitor: ["Is-it-up check", "Is-it-up checks"],
  analytics_snapshot: ["Who uses it", "Who uses it"],
  agent_message: ["Message between businesses", "Messages between businesses"],
  handshake_meeting: ["Meeting between businesses", "Meetings between businesses"],
  crisis: ["Trouble online", "Trouble online"],
  sequence: ["Set of emails", "Sets of emails"],
  tracked_link: ["Short link", "Short links"],
  browser_run: ["Work done in a browser", "Work done in a browser"],
  content: ["Piece of content", "Content"],
  pitch: ["Press pitch", "Press pitches"],
  app_connection: ["Connected tool", "Connected tools"],
};
const many = (title: string): string =>
  /[^aeiou]y$/.test(title) ? `${title.slice(0, -1)}ies` : /(s|ch|sh|x)$/.test(title) ? `${title}es` : `${title}s`;
export const oneCalled = (kind: string, title?: string): string => CALLED[kind]?.[0] ?? title ?? sentence(kind);
export const manyCalled = (kind: string, title?: string): string => CALLED[kind]?.[1] ?? many(title ?? sentence(kind));

const GOOD =
  "paid won active signed accepted done executed solved succeeded completed published approved delivered filed verified shipped closed_won customer advocate expansion";
const WAIT = "overdue pending waiting expiring at_risk needs_review partially_paid due";
const BAD = "failed missed breached critical disputed";
const NOW = "sent open in_progress scheduled running opportunity proposal_sent meeting_scheduled";
const LABEL: Record<string, string> = {
  executed: "Done",
  succeeded: "Received",
  void: "Cancelled",
  partially_paid: "Partly paid",
  mql: "Lead",
  sql: "Good lead",
  opportunity: "Talking",
  subscriber: "Subscriber",
  lead: "Lead",
  customer: "Customer",
  pending: "Waiting for your yes",
  shadow: "On trial, not sent",
  todo: "To do",
};
export function status(key: string): { label: string; tone: Tone } {
  const has = (list: string) => list.split(" ").includes(key);
  const tone: Tone = has(GOOD)
    ? "good"
    : has(BAD)
      ? "critical"
      : has(WAIT)
        ? "warning"
        : has(NOW)
          ? "accent"
          : "neutral";
  return { label: LABEL[key] ?? sentence(key), tone };
}

const DATE: Record<string, string> = {
  reminder: "Reminder",
  meeting: "Meeting",
  bill_due: "Bill to pay",
  invoice_due: "Money due to you",
  obligation: "Promise in a contract",
  compliance: "Must be filed",
  contract_ends: "Contract ends",
  licence_ends: "Licence ends",
  renewal: "Renewal",
  project_due: "Job due",
  asset_renews: "Renews",
};
export const dateWord = (kind: string): string => DATE[kind] ?? sentence(kind);

const MOVES: Record<string, string> = {
  revenue: "What you earn",
  profit: "What you keep",
  churn: "Who stays",
};
export const movesWord = (m: string): string => MOVES[m] ?? sentence(m);

const PROPERTY: Record<string, string> = {
  created_at: "Added",
  body: "Text",
  sla_due_at: "Answer promised by",
  sla_warned: "Warned it was late",
  sentiment: "How they sound",
  auto_renews: "Renews by itself",
  notice_days: "Days of notice",
  unit_minor: "Price each",
  start_date: "Starts",
  end_date: "Ends",
  updated_at: "Last changed",
  paid_at: "Paid",
  due_on: "Due",
  due_date: "Due",
  tax_rate_bp: "Tax rate",
  total_minor: "Total",
  subtotal_minor: "Before tax",
  value_minor: "Worth",
  lifetime_value_minor: "Paid you so far",
  counterparty: "With",
  counterparty_email: "Their email",
  csat: "How happy they were (1 to 5)",
  why_now: "Why now",
  lead_score: "Lead score",
  stage_key: "Stage",
  first_reply_due_at: "First reply due",
};
export const propertyWord = (name: string): string =>
  PROPERTY[name] ?? sentence(name.replace(/_(minor|cents|at|on|bp|key)$/, "")).replace(/^Minor$/, "Amount");
