/** What every post screen reads and refreshes, in one place. */
import { bpath, gpath, useApi, useMe } from "@/lib/queries";
import type { PlatformInfo, Variant } from "@/lib/types";

export const useChannels = (bid: string) =>
  useApi<{ platforms: PlatformInfo[]; practice_mode: boolean }>(gpath(bid, "/channels"));

/** Lists to read again after anything about a post changed. */
export const touches = (bid: string) => [
  ...[gpath(bid, "/content"), gpath(bid, "/posts"), gpath(bid, "/experiments")],
  ...[bpath(bid, "/decisions"), bpath(bid, "/cockpit")],
];

/** Whose name a post carries: the account it goes to, else the business's. */
export function useFaces(bid: string) {
  const { data } = useChannels(bid);
  const mine = useMe().data?.businesses.find((b) => b.id === bid);
  return {
    platforms: data?.platforms,
    /** Someone who may only look: the server refuses their changes, so the buttons are left out. */
    looking: mine?.role === "viewer",
    faceOf: (v: Pick<Variant, "platform" | "account_id">) => {
      const p = data?.platforms.find((x) => x.key === v.platform);
      const a = p?.accounts.find((x) => x.id === (v.account_id ?? p.posts_to));
      return { name: a?.name ?? mine?.name ?? "Your business", handle: a?.handle ?? null };
    },
  };
}
