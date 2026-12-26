import { Lightbulb } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "product",
  title: "Product",
  blurb: "Ideas to make next, problems to fix, what's new, and whether it is all working",
  icon: Lightbulb,
  group: "work",
  order: 15,
  area: "product",
  tabs: [
    { id: "ideas", label: "Ideas and plans", keywords: ["roadmap", "feature", "request", "to build", "wish list"] },
    { id: "problems", label: "Problems", keywords: ["bugs", "broken", "fix", "fault", "complaint"] },
    { id: "releases", label: "What's new", keywords: ["release", "launch", "announce", "changes", "shipped"] },
    { id: "monitors", label: "Is it up?", keywords: ["uptime", "down", "outage", "watch", "address", "status"] },
    { id: "usage", label: "Who uses it", keywords: ["active people", "sign-ups", "steps", "come back", "retention"] },
    { id: "mistakes", label: "Mistakes", keywords: ["incidents", "went wrong", "lessons", "log"] },
  ],
  keywords: ["roadmap", "bugs", "releases", "uptime", "usage", "incidents", "menu", "services"],
  opens: ["product_item", "release", "monitor", "incident"],
};
