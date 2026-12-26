import { Handshake } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "sales",
  title: "Sales",
  blurb: "Deals that need a push, proposals, prices and partners",
  icon: Handshake,
  group: "customers",
  order: 10,
  area: "gtm",
  opens: ["deal", "proposal", "contact", "outreach", "lead_research", "meeting_prep", "meeting_note"],
  tabs: [
    {
      id: "deals",
      label: "Deals",
      keywords: ["pipeline", "slipping", "stuck", "next step", "follow up", "won", "lost", "opportunity"],
    },
    { id: "proposals", label: "Proposals", keywords: ["send a proposal", "offer", "pitch"] },
    { id: "leads", label: "Leads", keywords: ["prospects", "research", "first email", "fit", "outreach"] },
    { id: "meetings", label: "Meetings", keywords: ["meeting notes", "brief", "prepare", "call"] },
    { id: "prices", label: "Prices", keywords: ["price list", "price test", "discount", "charge more"] },
    {
      id: "partners",
      label: "Partners",
      area: "network",
      keywords: ["referral", "commission", "reseller", "media kit", "keep in touch"],
    },
    { id: "results", label: "Results", keywords: ["win rate", "why deals are lost", "scorecard"] },
  ],
  keywords: ["sell", "deal", "proposal", "lead", "prospect", "price", "partner", "win customers"],
};
