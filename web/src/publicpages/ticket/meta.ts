import type { PublicMeta } from "@/hubs/types";

/** A customer's own page for one question they asked. No sign-in: the link in their email is the key. */
export const pub: PublicMeta = { id: "ticket", path: "/ticket/$token" };
