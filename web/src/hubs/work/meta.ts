import { ClipboardCheck } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "work",
  title: "Work and support",
  blurb: "Jobs, customer questions, suppliers and who is free",
  icon: ClipboardCheck,
  group: "work",
  order: 10,
  area: "ops",
  tabs: [
    { id: "jobs", label: "Jobs", keywords: ["project", "steps", "tasks", "delivery", "profit"] },
    { id: "questions", label: "Questions", keywords: ["tickets", "support", "help desk", "reply"] },
    { id: "articles", label: "Help articles", keywords: ["knowledge", "answers", "faq"] },
    { id: "customers", label: "Customers", keywords: ["health", "at risk", "renewals", "getting started"] },
    { id: "time", label: "Team time", keywords: ["capacity", "hours", "timesheet", "who is free", "plan"] },
    { id: "suppliers", label: "Suppliers", keywords: ["vendors", "orders", "purchase order", "buying"] },
    { id: "settings", label: "How we deliver", keywords: ["quality check", "checklist", "weekly hours"] },
  ],
  keywords: ["operations", "projects", "tickets", "support", "vendors", "time", "quality"],
  opens: [
    "project",
    "task",
    "ticket",
    "help_article",
    "article_gap",
    "purchase_order",
    "vendor",
    "customer_onboarding",
  ],
};
