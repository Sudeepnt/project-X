import type { PublicMeta } from "../../hubs/types";

/** The page an investor opens from a data room share link. The server writes this address into the link. */
export const pub: PublicMeta = { id: "data-room", path: "/data-room/$token" };
