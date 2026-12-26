import { sentence } from "@/lib/format";

export const MODELS = "/api/v1/platform/models";

/** "finance.read_bill" as a person reads it: "Read bill (finance)". */
export function taskWord(task: string): string {
  const parts = task.split(".");
  const last = parts.pop() ?? task;
  const where = parts.join(" ").replace(/_/g, " ");
  return where ? `${sentence(last)} (${AREA[where] ?? where})` : sentence(last);
}
const AREA: Record<string, string> = {
  gtm: "marketing and sales",
  ops: "customer work",
  spine: "the whole product",
  hr: "people",
};

const HOST: Record<string, string> = {
  offline: "Built-in stand-in (for practice only)",
  openai: "Our own model server",
  anthropic: "Anthropic",
};
export const hostWord = (name: string): string => HOST[name] ?? sentence(name);
