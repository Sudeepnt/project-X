import { HeartPulse } from "lucide-react";
import type { DeskMeta } from "@/hubs/types";

export const desk: DeskMeta = {
  id: "health",
  title: "Is it all running",
  icon: HeartPulse,
  order: 90,
  staffOnly: true,
};
