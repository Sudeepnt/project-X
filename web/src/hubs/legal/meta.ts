import { Scale } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "legal",
  title: "Contracts and deadlines",
  blurb: "Agreements, signatures, filing dates, licences and policies",
  icon: Scale,
  group: "company",
  order: 10,
  area: "legal",
  opens: ["contract", "compliance_item", "licence", "ip_asset"],
  tabs: [
    { id: "contracts", label: "Contracts", keywords: ["agreement", "NDA", "sign", "signature", "redline"] },
    { id: "deadlines", label: "Deadlines", keywords: ["filing", "tax return", "due date", "calendar", "compliance"] },
    { id: "licences", label: "Licences", keywords: ["license", "registration", "permit", "expiry"] },
    { id: "ip", label: "Trademarks and domains", keywords: ["trademark", "patent", "design", "copyright", "domain"] },
    {
      id: "policies",
      label: "Policies and privacy",
      keywords: ["privacy policy", "terms", "cookies", "erase data", "data request"],
    },
    { id: "clauses", label: "Standard wording", keywords: ["clause", "clause library", "our terms"] },
    { id: "audit", label: "Records for your auditor", keywords: ["audit", "auditor", "year end records", "download"] },
    { id: "settings", label: "Settings", keywords: ["templates", "new hire", "rules that do not apply"] },
  ],
  keywords: ["legal", "lawyer", "contract", "compliance", "rules", "licence", "policy", "deadline", "audit"],
};
