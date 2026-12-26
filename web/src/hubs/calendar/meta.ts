import { CalendarDays } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "calendar",
  title: "Calendar",
  blurb: "What is booked, and what must not be forgotten",
  icon: CalendarDays,
  group: "work",
  order: 30,
  // Events and reminders are their own department on the server ("calendar"); every member may read them.
  area: "calendar",
  opens: ["event", "calendar_event", "reminder"],
  tabs: [
    {
      id: "calendar",
      label: "Calendar",
      keywords: ["week", "agenda", "meetings", "events", "book a meeting", "invite"],
    },
    { id: "reminders", label: "Reminders", keywords: ["remember", "due", "renewal", "deadline", "follow up", "to do"] },
    { id: "free", label: "Free time", keywords: ["free slot", "when can we meet", "availability", "open time"] },
    {
      id: "setup",
      label: "Hours and calendars",
      keywords: ["working hours", "settings", "connect", "set-up", "google calendar", "outlook", "sync"],
    },
  ],
  keywords: ["meeting", "reminder", "schedule", "appointment", "diary", "agenda", "invitation", "remind me"],
};
