export interface WorkKind {
  key: string;
  name: string;
}
export interface Item {
  id: string;
  kind: string;
  title: string;
  summary: string;
  url: string;
  source: string;
  sites: string[];
  votes: number;
  published_on: string | null;
  seen_at: string;
  work: WorkKind[];
  /** strong: clients it touches were told at once; possible: it waits for one of us. */
  strength: string;
  price_text: string;
  countries: string[];
  status: string;
  note: string;
  checked_at: string | null;
  touches: { id: string; name: string; state: string }[];
}
export interface Items {
  items: Item[];
  more: boolean;
  counts: Record<string, number>;
  kinds_of_work: WorkKind[];
}
export interface PlaceWeLook {
  key: string;
  name: string;
  about: string;
  worked_at: string | null;
  state: string;
  problem: string;
  kept: number;
}
export interface Feed {
  id: string;
  name: string;
  url: string;
  kind: string;
  read_at: string | null;
  problem: string;
}
export interface Where {
  sources: PlaceWeLook[];
  feeds: Feed[];
  searches: number;
  figures: { key: string; value: number; as_of: string; source: string; url: string }[];
}

export const WORLD = "/api/v1/bench/world";
export const KINDS: { value: string; label: string }[] = [
  { value: "release", label: "Something new came out" },
  { value: "price", label: "A price changed" },
  { value: "rule", label: "A new rule or law" },
  { value: "news", label: "Other news" },
];
