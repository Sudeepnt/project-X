import type { PublicMeta } from "@/hubs/types";

/** A business's published privacy policy, terms or cookie notice, for anyone with the link. No sign-in. */
export const pub: PublicMeta = { id: "policy", path: "/policies/$slug/$kind" };
