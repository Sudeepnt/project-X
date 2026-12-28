import { ClipboardCheck } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "work",
  title: "Work",
  blurb: "Jobs, customers, suppliers and who is free",
  icon: ClipboardCheck,
  group: "work",
  order: 10,
  area: "ops",
  tabs: [
    { id: "jobs", label: "Jobs", keywords: ["project", "steps", "tasks", "delivery", "profit"] },
    { id: "customers", label: "Customers", keywords: ["health", "at risk", "renewals", "getting started"] },
    { id: "time", label: "Team time", keywords: ["capacity", "hours", "timesheet", "who is free", "plan"] },
    { id: "suppliers", label: "Suppliers", keywords: ["vendors", "orders", "purchase order", "buying"] },
    { id: "settings", label: "How we deliver", keywords: ["quality check", "checklist", "weekly hours"] },
  ],
  keywords: ["operations", "projects", "vendors", "time", "quality"],
  opens: ["project", "task", "purchase_order", "vendor", "customer_onboarding"],
};
