import { LifeBuoy } from "lucide-react";
import type { DeskMeta } from "@/hubs/types";

export const desk: DeskMeta = {
  id: "support",
  title: "Support",
  icon: LifeBuoy,
  order: 15,
  opens: ["support_request"],
};
