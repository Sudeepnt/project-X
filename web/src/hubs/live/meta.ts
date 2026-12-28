import { Activity } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "live",
  title: "Live",
  blurb: "Who is doing what for you right now",
  icon: Activity,
  group: "ai",
  order: 1,
  tabs: [],
  keywords: [
    ...["agents", "departments", "org chart", "organisation", "who is working", "what is happening", "right now"],
    ...["status", "board", "progress", "floor", "our people", "team"],
  ],
};
