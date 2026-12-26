import { TrendingUp } from "lucide-react";
import type { DeskMeta } from "@/hubs/types";

/** Our own company: its numbers, how far the plan has come, and what nobody knows yet. Staff only. */
export const desk: DeskMeta = {
  id: "company",
  title: "How we are doing",
  icon: TrendingUp,
  order: 70,
  staffOnly: true,
};
