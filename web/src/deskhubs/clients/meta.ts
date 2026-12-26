import { Building2 } from "lucide-react";
import type { DeskMeta } from "@/hubs/types";

/** The businesses each of our people looks after, one at a glance. Operators see theirs, staff see every one. */
export const desk: DeskMeta = {
  id: "clients",
  title: "Businesses",
  icon: Building2,
  order: 10,
  opens: ["business"],
};
