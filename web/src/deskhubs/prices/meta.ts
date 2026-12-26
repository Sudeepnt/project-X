import { Tags } from "lucide-react";
import type { DeskMeta } from "@/hubs/types";

/** Tests of what our own plans should cost. Staff only. */
export const desk: DeskMeta = {
  id: "prices",
  title: "Price tests",
  icon: Tags,
  order: 75,
  staffOnly: true,
};
