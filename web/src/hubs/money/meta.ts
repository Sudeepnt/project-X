import { HandCoins } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "money",
  title: "Getting paid",
  blurb: "Quotes, invoices and the money coming in",
  icon: HandCoins,
  group: "money",
  order: 10,
  area: "finance",
  opens: ["invoice", "quote", "credit_note"],
  tabs: [
    { id: "invoices", label: "Invoices", keywords: ["bill a customer", "send an invoice", "overdue", "owed"] },
    { id: "quotes", label: "Quotes", keywords: ["estimate", "proposal", "price for a customer"] },
    { id: "payments", label: "Payments", keywords: ["money received", "record a payment", "bank transfer"] },
    { id: "credits", label: "Credits and refunds", keywords: ["credit note", "refund", "money back"] },
    { id: "subscriptions", label: "Subscriptions", keywords: ["plan", "monthly price", "repeat billing"] },
    { id: "usage", label: "Charging by use", keywords: ["per hour", "per visit", "metered", "extra units"] },
  ],
  keywords: ["invoice", "quote", "payment", "receipt", "customer owes", "who owes me", "get paid", "money in"],
};
