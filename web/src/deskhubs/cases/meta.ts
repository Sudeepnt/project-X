import { Scale } from "lucide-react";
import type { DeskMeta } from "@/hubs/types";

export const desk: DeskMeta = {
  id: "cases",
  title: "Expert cases",
  icon: Scale,
  order: 50,
  outside: true,
  opens: ["desk_case"],
};
