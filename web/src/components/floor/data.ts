/** What the live view reads, for a client and for our own people's desk: the same shapes, from two addresses. */
import { useEffect } from "react";
import { bpath, useApi } from "@/lib/queries";

export type AgentState = "working" | "needs_you" | "with_us" | "waiting" | "quiet";

export interface FloorAgent {
  key: string;
  title: string;
  state: AgentState;
  /** It is at it this very moment, or was a minute ago. */
  now: boolean;
  line: string;
  at: string | null;
  needs_you: number;
  with_us: number;
  in_hand: number;
  done_today: number;
}

export interface FloorRoom {
  key: string;
  name: string;
  head: string | null;
  agents: FloorAgent[];
  working: number;
  needs_you: number;
  with_us: number;
  done_today: number;
  now: Pick<FloorAgent, "key" | "title" | "state" | "line" | "at" | "now"> | null;
}

export interface Job {
  key: string;
  title: string;
  kind: string;
  agent: string;
  agent_title: string;
  department: string;
  decision_id: string | null;
  subject: { kind: string; id: string } | null;
  since: string;
  done_at: string | null;
  outcome: string | null;
  minutes: number | null;
}

export interface OurPerson {
  id: string;
  name: string;
  part: "looks_after" | "stands_in" | "helps";
  away: boolean;
  here: boolean;
  last_here: string | null;
  doing: Job[];
  in_hand: number;
  done_today: number;
  done_week: number;
  minutes_week: number;
  latest: Job | null;
}

export interface OwnPerson {
  id: string;
  name: string;
  role: string;
  areas: string[] | null;
  here: boolean;
  last_here: string | null;
  doing: { key: string; title: string; step: string; department: string }[];
  in_hand: number;
  answered_today: number;
}

export interface Floor {
  at: string;
  mark: string;
  business: { id: string; name: string };
  counts: Record<
    "departments" | "agents" | "people" | "our_people" | "working" | "needs_you" | "with_us" | "done_today",
    number
  >;
  first: { decision_id: string; title: string } | null;
  assistant: FloorRoom | null;
  departments: FloorRoom[];
  projectx: { people: OurPerson[]; waiting: number; oldest: string | null; in_hand: number; done_today: number };
  team: OwnPerson[];
}

export const COLUMNS = ["next", "working", "with_us", "needs_you", "done"] as const;
export type ColumnKey = (typeof COLUMNS)[number];

export interface WorkCard {
  key: string;
  title: string;
  agent: string;
  agent_title: string;
  step: string;
  at: string | null;
  when: "since" | "due" | "starts";
  late: boolean;
  /** The next step is someone else's: a customer, a supplier, a date. */
  waits?: boolean;
  /** It runs this very moment. */
  live?: boolean;
  done: number | null;
  of: number | null;
  person: { name: string; side: "team" | "projectx" } | null;
  decision_id: string | null;
  can_yes: boolean;
  /** It waits for them, and our people could take it. */
  can_send?: boolean;
  ref?: { kind: string; id: string } | null;
  earlier?: boolean;
  outcome?: string;
  minutes?: number;
}

export interface Room extends FloorRoom {
  at: string;
  goal: { text: string; set: boolean };
  learned: { text: string; agent: string; new: boolean }[];
  columns: Record<ColumnKey, WorkCard[]>;
  /** `outside`: under way, but the next step is a customer's or a supplier's. Not counted as working. */
  totals: Record<ColumnKey | "outside", number>;
  our_people: Pick<OurPerson, "id" | "name" | "part" | "here" | "last_here">[];
}

export interface OurRoom {
  at: string;
  name: string;
  people: OurPerson[];
  /** The kinds of work that always go to them. */
  always: string[];
  columns: Record<"next" | "working" | "needs_you" | "done", WorkCard[]>;
  totals: Record<"next" | "working" | "needs_you" | "done", number>;
  week: { done: number; minutes: number };
}

export type Screen = {
  key: string;
  agent: string;
  agent_title: string;
  title: string;
  state: string;
  at: string;
  live: boolean;
  decision_id: string | null;
  ref: { kind: string; id: string } | null;
} & (
  | { shape: "post"; platform: string; text: string; picture: string | null; also: number }
  | { shape: "chat"; messages: { from: "them" | "us"; text: string }[] }
  | { shape: "paper"; title: string; rows: { label: string; value: string }[]; total: string | null }
  | { shape: "steps"; steps: number; done: number; host?: string }
  | { shape: "page"; url: string; lines: string[] }
  | { shape: "letter"; subject: string; text: string }
  | { shape: "note"; text: string }
);

export type DayState = "done" | "now" | "planned" | "asked" | "late";

export interface DayItem {
  at: string;
  title: string;
  note: string;
  agent: string | null;
  agent_title: string | null;
  decision_id: string | null;
  ref: { kind: string; id: string } | null;
}

export interface DayBlock {
  key: string;
  state: DayState;
  start: string;
  end: string;
  title: string;
  note: string;
  /** How many pieces of work; `items` names the newest of them. */
  n: number;
  agents: { key: string; title: string }[];
  items: DayItem[];
}

export interface DayLane {
  key: string;
  name: string;
  kind: "meetings" | "department" | "agent" | "projectx" | "team" | "us";
  blocks: DayBlock[];
  here?: boolean;
  last_here?: string | null;
  away?: boolean;
  /** On the desk: how many clients' cards wait for this one of us. */
  waiting?: number;
  in_hand?: number;
  me?: boolean;
}

/** Today by the hour, midnight to midnight where the business is. */
export interface Day {
  at: string;
  day: string;
  timezone: string;
  from: string;
  until: string;
  lanes: DayLane[];
}

export interface Pulse {
  needs_you: number;
  with_us: number;
  running: number;
  mark: string;
}

export const floorPath = (bid: string, rest = "") => bpath(bid, `/floor${rest}`);
const BEAT = 4_000;
/** Even with nothing new, "just now" grows old. */
const SETTLE = 45_000;

/** A page that follows the business: a light question every few seconds, and the whole answer again only when
 * something moved. A tab in the background asks nothing. */
export function useFloorLive<T>(bid: string, path: string) {
  const pulse = useApi<Pulse>(floorPath(bid, "/pulse"), { refetchInterval: BEAT });
  const mark = pulse.data?.mark;
  const q = useApi<T>(path, { refetchInterval: SETTLE });
  const { refetch } = q;
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new mark is the reason to look again
  useEffect(() => {
    if (mark) refetch();
  }, [mark]);
  return q;
}
