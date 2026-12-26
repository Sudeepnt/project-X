import type { PublicMeta } from "@/hubs/types";

/** The page a signer opens from the "Please sign" email. No sign-in: the link is the key. */
export const pub: PublicMeta = { id: "sign", path: "/sign/$token" };
