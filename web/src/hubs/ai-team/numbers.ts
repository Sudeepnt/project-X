/** Each department's own numbers, named. The server sends them nested; what nobody named here is left out. */
import { formatMoney, formatNumber, formatPercent } from "@/lib/format";

type Kind = "count" | "money" | "share" | "basis" | "days" | "months";
const NAMES: Record<string, [label: string, kind: Kind]> = {
  "revenue.value_minor": ["Received in 30 days", "money"],
  customers: ["Customers", "count"],
  new_leads_30d: ["New leads in 30 days", "count"],
  new_customers_30d: ["New customers in 30 days", "count"],
  "churn.rate": ["Customers lost in 30 days", "share"],
  cash_minor: ["Cash", "money"],
  revenue_mtd_minor: ["Income this month", "money"],
  net_mtd_minor: ["Left after costs this month", "money"],
  receivables_overdue_minor: ["Overdue from customers", "money"],
  runway_months: ["Cash lasts", "months"],
  open_tickets: ["Open questions", "count"],
  tickets_past_sla: ["Waiting too long for a reply", "count"],
  active_projects: ["Jobs in progress", "count"],
  overdue_tasks: ["Late steps", "count"],
  "delivery.on_time_rate": ["Delivered on time", "share"],
  "delivery.avg_margin_bp": ["Kept from each job", "basis"],
  headcount: ["People", "count"],
  monthly_payroll_minor: ["Pay each month", "money"],
  off_today: ["Away today", "count"],
  "hiring.open_roles": ["Open roles", "count"],
  "hiring.candidates_in_pipeline": ["Candidates", "count"],
  active_contracts: ["Contracts in force", "count"],
  contracts_ending_60d: ["Ending in 60 days", "count"],
  unsigned_contracts: ["Not signed yet", "count"],
  software_monthly_minor: ["Software each month", "money"],
  "compliance.due_now": ["Deadlines due now", "count"],
  "compliance.missed": ["Deadlines missed", "count"],
  "compliance.on_time_rate": ["Done on time", "share"],
  open_items: ["Ideas and problems open", "count"],
  open_bugs: ["Problems open", "count"],
  "tech.monitors_down": ["Not reachable now", "count"],
  site_visitors_7d: ["Website visitors in 7 days", "count"],
  site_enquiries_7d: ["Website messages in 7 days", "count"],
};
const at = (from: unknown, path: string): unknown =>
  path
    .split(".")
    .reduce<unknown>((o, k) => (o && typeof o === "object" ? (o as Record<string, unknown>)[k] : undefined), from);

const written = (kind: Kind, n: number, currency: string | undefined): string => {
  if (kind === "money") return formatMoney(n, currency).replace("-", "\u2212"); // a true minus sign never wraps
  if (kind === "share") return formatPercent(n);
  if (kind === "basis") return formatPercent(n / 10_000);
  if (kind === "months") return n === 1 ? "1 month" : `${n.toFixed(1).replace(/\.0$/, "")} months`;
  return formatNumber(n);
};

export function ownNumbers(numbers: Record<string, unknown>, currency?: string): { label: string; value: string }[] {
  const own = typeof numbers.currency === "string" ? numbers.currency : currency;
  const out: { label: string; value: string }[] = [];
  for (const [path, [label, kind]] of Object.entries(NAMES)) {
    const value = at(numbers, path);
    if (typeof value === "number") out.push({ label, value: written(kind, value, own) });
  }
  return out;
}
