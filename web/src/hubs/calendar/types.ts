/** What the server sends for this area. Anything it adds later is simply not read; nothing here is required to stay. */

export interface Person {
  email: string;
  name: string | null;
}

export interface CalEvent {
  id: string;
  title: string;
  description: string;
  location: string | null;
  /** meeting | focus | other, and whatever comes later. */
  kind: string;
  starts_at: string;
  ends_at: string;
  /** scheduled | cancelled */
  status: string;
  attendees: Person[];
  contact_id: string | null;
  /** An invitation has gone out at least once. */
  invited: boolean;
  /** The people invited have the latest time. */
  invite_up_to_date: boolean;
  /** person | agent */
  source: string;
  created_at: string | null;
  /** The card about telling the people invited, while it is not finished. */
  invite_decision_id?: string | null;
  /** waiting (for a yes) | yours (to tell them by hand) | sending | failed, or nothing when no email is owed. */
  invite_state?: string | null;
}

export interface Reminder {
  id: string;
  title: string;
  notes: string;
  kind: string;
  importance: string;
  due_at: string;
  all_day: boolean;
  notify_before_minutes: number[];
  repeat: string;
  next_notify_at: string | null;
  last_notified_at: string | null;
  /** active | done | dismissed */
  status: string;
  /** person | agent | calendar */
  source: string;
  event_id: string | null;
  overdue: boolean;
  created_at: string | null;
}

export interface Slot {
  starts_at: string;
  ends_at: string;
}
export interface FreeTime {
  timezone: string;
  slots: Slot[];
}

/** A day's opening times: [["09:00", "13:00"], ["14:00", "18:00"]]. */
export type Windows = [string, string][];
export interface Hours {
  working_hours: Record<string, Windows>;
  buffer_minutes: number;
  min_notice_minutes: number;
  slot_step_minutes: number;
  default_duration_minutes: number;
}

export interface Connection {
  id: string;
  provider: string;
  label: string;
  status: string;
  push_events: boolean;
  last_synced_at: string | null;
  last_error: string | null;
}

export interface Captured {
  created: Reminder[];
  skipped: { title: string; reason: string }[];
}

/** The little of a decision card this area shows. */
export interface Card {
  id: string;
  /** approval | manual_task | ... */
  kind: string;
  status: string;
  title: string;
  summary: string;
  if_no: string | null;
}

export interface ContactLite {
  id: string;
  name: string | null;
  company: string | null;
  email: string | null;
  handles?: Record<string, string>;
}

/** What a new event starts from when it is opened from a free time or a place on the week. */
export interface EventStart {
  day?: string;
  time?: string;
  minutes?: number;
  /** An event to book again: its words and people are copied, its time is not. */
  copy?: CalEvent;
}

/** What a new reminder starts from. */
export interface ReminderStart {
  title?: string;
  /** Said above the form when it was opened for a reason ("We found no day in that"). */
  why?: string;
}
