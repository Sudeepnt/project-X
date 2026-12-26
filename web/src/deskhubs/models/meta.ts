import { Cpu } from "lucide-react";
import type { DeskMeta } from "@/hubs/types";

/** The small AI models we teach ourselves from approved work: what can be taught, checked and put to work. */
export const desk: DeskMeta = {
  id: "models",
  title: "Our own AI",
  icon: Cpu,
  order: 80,
  staffOnly: true,
};
