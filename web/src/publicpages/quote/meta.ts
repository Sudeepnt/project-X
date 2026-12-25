import type { PublicMeta } from "@/hubs/types";

/** The page a customer opens from the quote email, to accept or decline. No sign-in: the link is the key. */
export const pub: PublicMeta = { id: "quote", path: "/quote/$token" };
