import { LifeBuoy } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "support",
  title: "Support",
  blurb: "What customers ask, and your answers",
  icon: LifeBuoy,
  group: "customers",
  order: 20,
  area: "ops",
  tabs: [
    {
      id: "questions",
      label: "Questions",
      keywords: ["tickets", "support", "help desk", "reply", "customer queries", "complaints"],
    },
    { id: "articles", label: "Help articles", keywords: ["knowledge", "answers", "faq"] },
    { id: "numbers", label: "How it's going", keywords: ["reply time", "happiness", "csat", "satisfaction"] },
    { id: "set-up", label: "Set-up", keywords: ["help page", "promise", "sla", "sign off", "support email"] },
  ],
  keywords: ["tickets", "help desk", "customer service", "queries", "complaints", "issues"],
  opens: ["ticket", "help_article", "article_gap"],
};
