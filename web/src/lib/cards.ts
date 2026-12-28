/**
 * Reading cards by their ids. A page that shows ten things waiting for a yes asks the server once, not ten times: what
 * is asked for within the same moment goes together.
 */
import { ApiError, api } from "./api";
import { bpath } from "./queries";
import type { Decision } from "./types";

const AT_ONCE = 100; // what the server takes in one go
interface Ask {
  id: string;
  give: (d: Decision) => void;
  fail: (e: unknown) => void;
}
const open = new Map<string, Ask[]>();

export function oneOfMany(bid: string, id: string): Promise<Decision> {
  return new Promise((give, fail) => {
    const asks = open.get(bid);
    if (asks && asks.length < AT_ONCE) {
      asks.push({ id, give, fail });
      return;
    }
    const mine: Ask[] = [{ id, give, fail }];
    open.set(bid, mine);
    setTimeout(async () => {
      if (open.get(bid) === mine) open.delete(bid);
      const ids = [...new Set(mine.map((a) => a.id))];
      try {
        const cards =
          ids.length === 1
            ? [await api.get<Decision>(bpath(bid, `/decisions/${ids[0]}`))]
            : (await api.get<{ items: Decision[] }>(bpath(bid, `/decisions?ids=${ids.join(",")}`))).items;
        const by = new Map(cards.map((c) => [c.id, c]));
        for (const a of mine) {
          const card = by.get(a.id);
          if (card) a.give(card);
          else a.fail(new ApiError(404, { detail: "Decision not found" }));
        }
      } catch (e) {
        for (const a of mine) a.fail(e);
      }
    }, 5);
  });
}
