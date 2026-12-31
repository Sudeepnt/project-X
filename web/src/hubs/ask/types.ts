/** The shapes this area reads. Anything the server adds later is ignored, never a crash. */
import type { Turn } from "@/cockpit/ask";

export interface Hit {
  app?: string;
  title?: string;
  snippet?: string;
  at?: string | null;
  mail_id?: string | null;
  /** One of the business's own things. */
  own_id?: string | null;
}
export interface Slot {
  starts_at: string;
  ends_at: string;
}
export interface StepResult {
  op?: string;
  ok?: boolean;
  say?: string;
  decision_id?: string | null;
  reminder_id?: string | null;
  event_id?: string | null;
  slots?: Slot[];
  items?: (string | Hit)[];
  problems?: unknown[];
  /** A tool from the toolbox did this step: which use it was, and the files it made. */
  use_id?: string;
  files?: { name: string; url: string | null }[];
}
export type FullTurn = Omit<Turn, "results"> & {
  understood?: string;
  reflections?: (string | null)[];
  results?: StepResult[];
};

export interface Note {
  id: string;
  user_id: string | null;
  kind: string;
  key: string;
  value: string;
  source: string;
  evidence: string;
  pinned: boolean;
  status: string;
  data: { due_at?: string; reminder_id?: string };
  supersedes_id: string | null;
  confirmed_at: string | null;
  created_at: string | null;
  ended_at: string | null;
}

export interface AssistantSettings {
  enabled: boolean;
  brief_time: string;
  brief_days: string[];
  quiet_start: string;
  quiet_end: string;
  channels: string[];
  max_nudges_per_day: number;
}
export interface Wakeup {
  id: string;
  wake_at: string;
  kind: string;
  reason: string;
  status: string;
  result?: { outcome?: string; signals?: string[] };
}
export interface Brief {
  outcome: string;
  signals: string[];
  title?: string;
  body?: string;
  undelivered?: string[];
}

export interface Mailbox {
  id: string;
  provider: string;
  address: string;
  status: string;
  last_synced_at: string | null;
  last_error: string | null;
}
export interface Mailboxes {
  items: Mailbox[];
  sign_in: { google: boolean; microsoft: boolean };
}
export interface Mail {
  id: string;
  direction: string;
  kind: string;
  from: { address: string; name: string };
  to: string[];
  subject: string;
  snippet: string;
  attachments: { name?: string; mime?: string; size_bytes?: number }[];
  contact_id: string | null;
  ref: { type: string; id: string } | null;
  received_at: string;
  text?: string;
}

export interface Channel {
  id: string;
  kind: string;
  label: string;
  verified: boolean;
}
export interface Channels {
  ready: {
    whatsapp: { available: boolean; inbound: boolean };
    push: { available: boolean; public_key: string | null };
  };
  channels: Channel[];
}
