export interface Request {
  id: string;
  number: number;
  kind: string;
  subject: string;
  page: string;
  status: string;
  asked_by: string;
  asked_by_name?: string;
  created_at: string | null;
  last_message_at: string | null;
  first_answer_at: string | null;
  solved_at: string | null;
  rating: number | null;
  /** We answered since they last looked. */
  unread: boolean;
}

export interface Line {
  id: string;
  side: string;
  author_name: string;
  body: string;
  at: string | null;
}

export interface Whole extends Request {
  messages: Line[];
}

export const KINDS: [string, string][] = [
  ["problem", "Something is wrong"],
  ["how", "How does it work"],
  ["bill", "A bill"],
  ["idea", "An idea"],
  ["other", "Something else"],
];
