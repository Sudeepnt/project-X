import { BookOpenCheck } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "books",
  title: "Books and reports",
  blurb: "Your bank, bills, profit and month end in one place",
  icon: BookOpenCheck,
  group: "money",
  order: 20,
  area: "finance",
  tabs: [
    { id: "overview", label: "Overview", keywords: ["cash", "forecast", "13 weeks", "how long cash lasts"] },
    { id: "bank", label: "Bank", keywords: ["statement", "bank lines", "matching", "reconcile", "upload"] },
    { id: "bills", label: "Bills", keywords: ["suppliers", "to pay", "payables", "expenses"] },
    { id: "month", label: "Month end", keywords: ["close the month", "closing", "checklist", "lock"] },
    {
      id: "reports",
      label: "Reports",
      keywords: ["profit and loss", "balance sheet", "budget", "plan", "monthly report"],
    },
    { id: "tax", label: "Tax", keywords: ["return", "filing", "tax collected"] },
    {
      id: "investors",
      minRole: "admin",
      label: "Investors",
      keywords: ["investor update", "data room", "share link", "documents"],
    },
    {
      id: "setup",
      label: "Set-up",
      keywords: ["invoice details", "tax rate", "reminders", "accountant", "accounting app"],
    },
  ],
  keywords: ["accounts", "accounting", "bookkeeping", "finance", "cash", "profit", "runway"],
  opens: [
    "bill",
    "bank_transaction",
    "month_close",
    "tax_filing",
    "investor_update",
    "management_report",
    "cash_forecast",
    "data_room_document",
  ],
};
