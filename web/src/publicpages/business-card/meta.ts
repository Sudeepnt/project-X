import type { PublicMeta } from "@/hubs/types";

/** A business's public facts (name, what it does, how to reach it) for anyone with the link. No sign-in. */
export const pub: PublicMeta = { id: "business-card", path: "/business/$slug" };
