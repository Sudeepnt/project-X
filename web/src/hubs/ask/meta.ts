import { Sparkles } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "ask",
  title: "Assistant",
  blurb: "Ask for anything, see what it remembers and choose when it speaks up",
  icon: Sparkles,
  group: "ai",
  order: 1,
  // No `area`: the assistant belongs to the person, not to one department, so everyone sees their own.
  opens: ["mail", "mail_message"],
  tabs: [
    {
      id: "talk",
      label: "Conversation",
      keywords: ["ask", "chat", "earlier questions", "what did I ask"],
    },
    {
      id: "knows",
      label: "What it knows",
      keywords: ["memory", "remember", "notes", "facts", "promises", "habits", "forget"],
    },
    { id: "mail", label: "Mail", keywords: ["mailbox", "email address", "connect email", "gmail", "outlook"] },
    {
      id: "reach",
      label: "How it reaches you",
      keywords: ["whatsapp", "phone", "browser notices", "push", "morning brief", "brief me", "alerts"],
    },
    {
      id: "settings",
      label: "Settings",
      keywords: ["quiet hours", "brief time", "do not disturb", "how often", "switch off the assistant"],
    },
  ],
  keywords: ["ask", "assistant", "ai", "chat", "memory", "brief", "helper"],
};
