import type { PublicMeta } from "@/hubs/types";

/** The page where people sign up for one of the business's events. Open to everyone, no sign-in. */
export const pub: PublicMeta = { id: "event", path: "/event/$slug/$event" };
