import { MessagesSquare } from "lucide-react";
import { BRAND } from "@/lib/brand";
import type { HubMeta } from "../types";

/** Belongs to no department: whoever works in the business may ask us something. */
export const hub: HubMeta = {
  id: "ask-us",
  title: `Contact ${BRAND.name}`,
  blurb: "Something is broken, a question, a bill or an idea. Free.",
  icon: MessagesSquare,
  group: "company",
  order: 90,
  tabs: [],
  keywords: ["help", "support", "contact", "report a problem", "bug", "feedback", "billing question", "talk to us"],
  opens: ["support_request"],
};
