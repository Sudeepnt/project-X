import { Puzzle } from "lucide-react";
import type { HubMeta } from "../types";

export const hub: HubMeta = {
  id: "extras",
  title: "Tools and extras",
  blurb: "Connections, jobs on websites, extra skills, public pages and moving in",
  icon: Puzzle,
  group: "ai",
  order: 40,
  tabs: [
    {
      id: "connections",
      label: "Connections",
      keywords: ["payments", "email account", "integration", "keys", "stripe"],
    },
    {
      id: "web-tasks",
      label: "Jobs on websites",
      keywords: ["browser", "robot", "website job", "script", "log in for me"],
    },
    { id: "skills", label: "Extra skills", keywords: ["add-on", "marketplace", "pack", "install", "plugin"] },
    {
      id: "programs",
      label: "Your own programs",
      keywords: ["key", "access key", "api", "developer", "sdk", "ontology", "program"],
    },
    { id: "public", label: "Public pages", keywords: ["public numbers", "open dashboard", "share", "profile"] },
    { id: "moving", label: "Moving in", keywords: ["import", "upload", "spreadsheet", "csv", "history", "blog feed"] },
    { id: "ways", label: "Free or paid", keywords: ["cost", "options", "free way", "upgrade", "professional"] },
    { id: "practice", label: "Practice mode", keywords: ["test", "sandbox", "go live", "rehearse"] },
    {
      id: "place",
      label: "Money, dates and region",
      keywords: ["currency", "time zone", "where is my data", "country"],
    },
  ],
  keywords: ["tools", "extras", "apps", "connect", "automation"],
  opens: ["browser_run", "pack_install", "history_import"],
};
