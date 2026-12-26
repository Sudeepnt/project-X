import { PackageCheck } from "lucide-react";
import type { DeskMeta } from "@/hubs/types";

/** Skills partners wrote for businesses here, waiting for our yes. Staff only. */
export const desk: DeskMeta = {
  id: "extras-review",
  title: "Skills from partners",
  icon: PackageCheck,
  order: 65,
  staffOnly: true,
  opens: ["skill"],
};
