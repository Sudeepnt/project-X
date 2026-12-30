/** The toolbox as the server sends it (spine/toolbox). */

export interface OptionSchema {
  type?: "string" | "integer" | "number" | "boolean";
  title?: string;
  description?: string;
  default?: unknown;
  enum?: string[];
  format?: string;
  /** Never shown back or kept: a password. */
  secret?: boolean;
  /** A box of several lines. */
  long?: boolean;
  /** Only asked while another option has this value (or one of these). */
  when?: Record<string, unknown>;
  minimum?: number;
  maximum?: number;
  maxLength?: number;
}

export interface Tool {
  key: string;
  group: string;
  title: string;
  blurb: string;
  /** The kinds of file it takes ("pdf", "png"); empty: it needs no file. "*": any file. */
  takes: string[];
  takes_words: string;
  /** The fewest and the most files. */
  files: [number, number];
  gives: "file" | "files" | "text" | "facts";
  options: { properties?: Record<string, OptionSchema>; required?: string[] };
  keywords: string[];
  /** False when this server lacks the program the tool needs. */
  ready: boolean;
  /** Heavy work: it is queued, and the page waits for it. */
  waits: boolean;
}

export interface Catalogue {
  groups: { key: string; title: string }[];
  tools: Tool[];
  keep_days: number;
}

export interface MadeFile {
  /** Hand this to another tool as an earlier file. Missing for our own employees, whose results are not kept. */
  id?: string;
  name: string;
  kind: string;
  size: number;
  url?: string | null;
  /** The file itself, for our own employees (nothing is stored). */
  data?: string;
}

export interface Use {
  id?: string;
  tool?: string;
  title?: string;
  status: "waiting" | "working" | "done" | "failed";
  by?: "person" | "ai" | "code";
  by_name?: string | null;
  note: string;
  text: string | null;
  facts: Record<string, unknown> | null;
  error: string | null;
  took_ms: number | null;
  created_at?: string;
  kept_until?: string;
  cleared?: boolean;
  inputs?: { name: string; kind: string; size: number }[];
  outputs: MadeFile[];
}

/** How a tool is used from here: the business's own address keeps results a week; our employees' keeps nothing. */
export interface Door {
  /** POST a form with `options`, `files` and `earlier`. */
  use: (key: string) => string;
  /** GET one use again while it waits. Left out where nothing waits. */
  one?: (id: string) => string;
  /** All of a use's files as one ZIP. */
  zip?: (id: string) => string;
  /** Addresses to read again after a use. */
  refresh: string[];
}
