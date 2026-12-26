import { Waypoints } from "lucide-react";
import type { HubMeta } from "../types";
export const hub: HubMeta = {
  id: "business",
  title: "The whole business on one map",
  blurb: "Start from a customer and walk to every invoice, job, contract and message",
  icon: Waypoints,
  group: "company",
  order: 10,
  opens: ["client", "person", "customer"],
  tabs: [
    { id: "customers", label: "Customers", keywords: ["one customer's story", "everything about a customer"] },
    { id: "things", label: "Everything you have", keywords: ["find a record", "list", "search", "browse"] },
    { id: "dates", label: "Every date", keywords: ["due", "deadlines", "coming up", "overdue"] },
    { id: "links", label: "How it connects", keywords: ["map", "from customer to money", "what affects what"] },
    {
      id: "record",
      label: "Permanent record",
      keywords: ["history", "log", "who did what", "check nothing was changed", "proof"],
    },
    { id: "export", label: "Take your data", keywords: ["export", "download", "backup", "leave", "copy"] },
  ],
  keywords: ["map", "records", "history", "customer story", "export", "everything"],
};
