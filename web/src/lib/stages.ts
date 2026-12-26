import { sentence } from "./format";

/** The steps from stranger to fan, in words anyone knows. A step we have no word for yet is shown as it is. */
const STAGES: Record<string, string> = {
  audience: "Has seen you",
  subscriber: "Subscriber",
  lead: "Lead",
  mql: "Ready to buy",
  sql: "Talking to you",
  opportunity: "Open deal",
  customer: "Customer",
  active: "Active customer",
  expansion: "Buying more",
  advocate: "Fan",
};

export const stageLabel = (stage: string) => STAGES[stage] ?? sentence(stage);
