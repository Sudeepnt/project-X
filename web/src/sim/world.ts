/** What the server says about the world outside: what came out, what it could mean, and what is watched. */
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/queries";
import type { Place } from "./data";

export interface Choice {
  /** The share of these customers who go to it. */
  takes: number;
  loses_minor: number | null;
  /** What we would take off the price, as a share. */
  cut: number;
  loses_with_cut_minor: number | null;
}
export interface PricedLine {
  name: string;
  now_minor: number;
  suggested_minor: number;
  lowest_minor: number;
  /** On the price list, so it can be changed or tested from here. */
  on_list: boolean;
}
export interface Effect {
  currency: string;
  share: number | null;
  won_minor: number;
  won_deals: number;
  shows: string;
  take: number;
  measured: boolean;
  cut: number;
  choices: Choice[];
  lines: PricedLine[];
  what: Record<string, unknown> | null;
  what_with_cut: Record<string, unknown> | null;
}
export interface OutsideItem {
  id: string;
  kind: string;
  work_name: string;
  title: string;
  says: string;
  url: string;
  source: string;
  published_on: string | null;
  found_on: string;
  price_text: string;
  checked: boolean;
  note: string;
  state: string;
  answer: string;
  means: string;
  do: string;
  effect: Effect;
}
export interface Watched {
  id: string;
  kind: string;
  value: string;
  label: string;
  origin: string;
  prices: string[];
  read_on?: string | null;
  problem: string;
}
export interface Figure {
  as_of: string;
  source: string;
  url: string;
}
export interface World {
  currency: string;
  items: OutsideItem[];
  watch: Watched[];
  looked_at: string | null;
  sources: string[];
  inflation: (Figure & { per_year: number }) | null;
  rates: (Figure & { currency: string; worth: number })[];
  kinds_of_work: { key: string; name: string }[];
  /** Only at the desk, where one answer carries both. */
  departments?: Department[];
}
export interface Known {
  what: string;
  use: string;
  how: string;
  count: number;
  latest: string | null;
  state: string;
  add: string;
}
export interface Department {
  area: string;
  title: string;
  state: string;
  latest: string | null;
  facts: Known[];
  feeds: { what: string; name: string; latest: string | null; state: string }[];
}

export const useWorld = (place: Place) => useApi<World>(place.world);
export const useAnswered = (place: Place, open: boolean) =>
  useApi<{ items: OutsideItem[] }>(open && !place.desk ? `${place.world}/answered` : null);

/** What an answer or a new price touches: the list itself, the opinions made from it, and the prices. */
const touched = (place: Place) => [
  place.world,
  place.opinions,
  `/api/v1/b/${place.bid}/strategy/pricing`,
  `/api/v1/b/${place.bid}/decisions`,
];

export const useAnswer = (place: Place) =>
  useAction((a: { id: string; answer: string }) => api.post(`${place.world}/${a.id}/answer`, { answer: a.answer }), {
    invalidate: touched(place),
  });

export interface NewPrice {
  id: string;
  line: string;
  new_minor: number;
  test: boolean;
}
export const useNewPrice = (place: Place, onDone: (decision: string | null) => void) =>
  useAction(
    ({ id, ...body }: NewPrice) =>
      api.post<{ decision_id: string | null; test_id: string | null }>(`${place.world}/${id}/price`, body),
    { invalidate: touched(place), onSuccess: (r) => onDone(r.decision_id) },
  );

export const useWatchMore = (place: Place, onDone: () => void) =>
  useAction((w: { kind: string; value: string }) => api.post(`${place.world}/watch`, w), {
    invalidate: [place.world],
    success: "It is watched from now on",
    onSuccess: onDone,
  });
export const useWatchLess = (place: Place) =>
  useAction((id: string) => api.delete(`${place.world}/watch/${id}`), {
    invalidate: [place.world],
    success: "Not watched any more",
  });
