import { Compass } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "strategy",
  title: "Plan and progress",
  blurb: "What you aim for, what could go wrong, and how it is going",
  icon: Compass,
  group: "company",
  order: 5,
  area: "strategy",
  tabs: [
    { id: "week", label: "This week", keywords: ["priorities", "agenda", "what matters", "coach", "CEO"] },
    { id: "targets", label: "What we aim for", keywords: ["targets", "objectives", "goals", "OKR", "aim"] },
    { id: "risks", label: "What could go wrong", keywords: ["risks", "risk list", "threats", "worry"] },
    {
      id: "score",
      label: "How it's going",
      keywords: ["scorecard", "score", "conditions", "something changed", "careful"],
    },
    {
      id: "outlook",
      label: "What to expect",
      keywords: ["prediction", "forecasts", "next month", "drivers", "what moves the business"],
    },
    { id: "weeks", label: "Past weeks", keywords: ["weekly review", "Monday note", "history", "mistakes"] },
    { id: "ideas", label: "Test an idea", keywords: ["demand", "demand check", "validate", "new product", "sign-ups"] },
    { id: "board", label: "For your board", keywords: ["board pack", "report", "investors", "quarter", "directors"] },
  ],
  keywords: ["strategy", "direction", "plan", "company", "where we are going"],
  opens: ["objective", "risk", "demand_check", "board_pack", "weekly_review"],
};
