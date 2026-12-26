import { GraduationCap } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "experts",
  title: "Experts and partners",
  blurb: "Ask an accountant, a lawyer or an agency, and the businesses you work with",
  icon: GraduationCap,
  group: "work",
  order: 40,
  // No `area`: asking a professional belongs to the whole business, not to one department.
  opens: ["desk_request", "expert_request", "a2a_task", "a2a_outbound", "handshake_link"],
  tabs: [
    {
      id: "ask",
      label: "Ask an expert",
      keywords: ["accountant", "lawyer", "tax adviser", "agency", "professional", "quote", "sign off", "advice"],
    },
    { id: "rules", label: "When one must sign", keywords: ["signature", "licence", "professional must sign"] },
    { id: "fees", label: "Fees", keywords: ["what it costs", "expert fees", "charges"] },
    {
      id: "businesses",
      label: "Businesses you work with",
      keywords: ["connect a business", "partners", "meeting", "find a time", "supplier", "keep in touch", "code"],
    },
    {
      id: "limits",
      label: "What your AI may agree to",
      keywords: ["permission", "signed permission", "mandate", "spend limit", "check a permission", "withdraw"],
    },
    {
      id: "messages",
      label: "Messages",
      keywords: ["other businesses", "assistant messages", "offer", "agent"],
    },
  ],
  keywords: ["accountant", "lawyer", "expert", "professional", "partner", "agency", "advice"],
};
